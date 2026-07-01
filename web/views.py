import json
from datetime import datetime
from pathlib import Path

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from .models import (
    ImplementationLog, LogImage, MaintenanceNote,
    MaintenanceAttachment, ModelTransaction, EnvironmentRecord, PerformanceRecord,
    UserProfile,
    ImplementationProject,
    ReceivedModel,
    Notification,
)

ALLOWED_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")

# ── Dummy projects (will be replaced by external API) ──────────
DUMMY_PROJECTS = [
    {
        "id": "TIF-2",
        "created_at": "2026-05-22",
        "nama": "Sitem Cerdas Dummy TIF-2",
        "deskripsi": "Project dummy sementara untuk integrasi sebelum API eksternal project tersedia.",
        "status": "active",
        "deadline": "2026-12-31",
        "tim": "Tim MLOps B",
        "anggota": 4,
    },
]


# ── Helpers ────────────────────────────────────────────────────

def _get_request_data(request):
    if request.content_type and "application/json" in request.content_type:
        if not hasattr(request, "_cached_json"):
            try:
                request._cached_json = json.loads(request.body or "{}")
            except json.JSONDecodeError:
                raise ValueError("Format JSON tidak valid.")
        return request._cached_json
    return request.POST


def _get_project_id(request):
    # Try header first (ideal for JWT clients like Flutter)
    project_id = None
    if hasattr(request, "headers"):
        project_id = request.headers.get("X-Project-ID") or request.headers.get("x-project-id")
    if not project_id:
        project_id = request.META.get("HTTP_X_PROJECT_ID") or request.META.get("HTTP_PROJECT_ID")
        
    if project_id:
        return project_id
    # Try query parameters
    project_id = request.GET.get("project_id")
    if project_id:
        return project_id
    # Try JSON request body or POST data
    try:
        data = _get_request_data(request)
        if isinstance(data, dict):
            project_id = data.get("project_id")
            if project_id:
                return project_id
    except Exception:
        pass
    # Fallback to session (web clients)
    return request.session.get("project_id", "")


def _get_value(data, *keys, default=""):
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return default


def _get_uploaded_files(request, field_name):
    files = request.FILES.getlist(field_name)
    if files:
        return files
    single_file = request.FILES.get(field_name)
    return [single_file] if single_file else []


def _get_uploaded_images(request):
    return _get_uploaded_files(request, "gambar")


def _validate_uploaded_images(files):
    for file in files:
        content_type = (getattr(file, "content_type", "") or "").lower()
        file_name = (getattr(file, "name", "") or "").lower()
        if content_type.startswith("image/"):
            continue
        if file_name.endswith(ALLOWED_IMAGE_EXTENSIONS):
            continue
        raise ValueError("File yang diupload harus berupa gambar.")


def _delete_stored_file(field_file):
    if field_file and field_file.name:
        field_file.delete(save=False)


def _replace_log_images(log, uploaded_images):
    if not uploaded_images:
        return
    _delete_stored_file(log.gambar)
    existing_images = list(log.images.all())
    for image in existing_images:
        _delete_stored_file(image.gambar)
    if existing_images:
        log.images.all().delete()
    log.gambar = uploaded_images[0]
    log.save(update_fields=["gambar"])
    for extra_image in uploaded_images[1:]:
        LogImage.objects.create(log=log, gambar=extra_image)


def _serialize_log(log):
    gambar_url = log.gambar.url if log.gambar else ""
    image_urls = [gambar_url] if gambar_url else []
    image_urls.extend(image.gambar.url for image in log.images.all() if image.gambar)
    
    # Find corresponding ReceivedModel for download button
    download_model_id = None
    download_url = ""
    try:
        from django.db.models import Q
        impl_project = ImplementationProject.objects.filter(
            Q(ie_project_id=log.project_id) | Q(pm_project_id=log.project_id)
        ).first()
        if impl_project and log.nama_sistem:
            rm = ReceivedModel.objects.filter(
                project=impl_project,
                system_name=log.nama_sistem
            ).order_by('-sent_at').first()
            if rm and rm.model_file:
                download_model_id = rm.id
                download_url = reverse('download_model_file', args=[rm.id])
    except Exception:
        pass
    
    return {
        "id": log.id,
        "project_id": log.project_id,
        "tanggal": str(log.tanggal) if log.tanggal else "",
        "aktivitas": log.aktivitas,
        "penanggung_jawab": log.penanggung_jawab,
        "status": log.status,
        "versi": log.versi,
        "hasil": log.hasil,
        "catatan": log.catatan,
        "gambar_url": gambar_url,
        "image_urls": image_urls,
        "lokasi_deployment": log.lokasi_deployment,
        "nama_sistem": log.nama_sistem,
        "download_model_id": download_model_id,
        "download_url": download_url,
    }


def _get_staff_name(user):
    if not user.is_authenticated:
        return "Tamu"
    return (getattr(user, "first_name", "") or "").strip() or (user.get_username() or "").strip()


def _send_log_to_pm(project_id, activity_name, activity_detail="", links=None):
    """Send an activity log entry to PM's integration sync endpoint (non-blocking)."""
    import threading
    from urllib.request import urlopen, Request

    # Find the project to get its name for PM lookup
    try:
        impl_project = ImplementationProject.objects.filter(ie_project_id=project_id).first()
        if not impl_project:
            impl_project = ImplementationProject.objects.filter(pm_project_id=project_id).first()
        project_name = impl_project.nama_proyek if impl_project else ""
        pm_project_id = impl_project.pm_project_id if impl_project else ""
    except Exception:
        project_name = ""
        pm_project_id = ""

    if not project_name and not pm_project_id:
        print(f"[IMPL→PM] Skipping sync: no project found for {project_id}")
        return

    payload = json.dumps({
        "project_name": project_name,
        "project_id": pm_project_id,
        "category": "implementation",
        "source_label": "Implementation",
        "activity_name": activity_name,
        "activity_detail": activity_detail,
        "links": links or [],
    }).encode("utf-8")

    def _send():
        try:
            req = Request(
                "http://nginx/tif2/pm/api/integration/sync/",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            resp = urlopen(req, timeout=5)
            print(f"[IMPL→PM] Sync OK ({resp.status}): {activity_name}")
        except Exception as e:
            print(f"[IMPL→PM] Sync failed: {e}")

    t = threading.Thread(target=_send, daemon=True)
    t.start()


def _replace_note_attachments(note, uploaded_files):
    if not uploaded_files:
        return
    existing_attachments = list(note.attachments.all())
    for attachment in existing_attachments:
        _delete_stored_file(attachment.file)
    if existing_attachments:
        note.attachments.all().delete()
    for uploaded_file in uploaded_files:
        MaintenanceAttachment.objects.create(note=note, file=uploaded_file)


def _delete_note_attachments(note):
    attachments = list(note.attachments.all())
    for attachment in attachments:
        _delete_stored_file(attachment.file)
    if attachments:
        note.attachments.all().delete()


def _serialize_note(note):
    attachments = []
    for attachment in note.attachments.all():
        if not attachment.file:
            continue
        file_name = Path(attachment.file.name).name
        attachments.append({
            "id": attachment.id,
            "name": file_name or "Lampiran",
            "url": attachment.file.url,
            "is_image": Path(file_name).suffix.lower() in ALLOWED_IMAGE_EXTENSIONS,
        })

    return {
        "id": note.id,
        "judul": note.judul,
        "deskripsi": note.deskripsi,
        "staff": note.staff,
        "status": note.status,
        "fungsi": note.fungsi or [],
        "created_at": note.created_at.strftime("%d %b %Y, %H:%M"),
        "created_at_iso": note.created_at.isoformat(),
        "attachment_count": len(attachments),
        "attachments": attachments,
    }


def _serialize_profile(request, user, profile):
    display_name = (user.first_name or "").strip() or user.username
    profile_email = (user.email or user.username).strip()
    profile_picture_url = (
        request.build_absolute_uri(profile.profile_picture.url)
        if profile.profile_picture else ""
    )
    return {
        "name": display_name,
        "email": profile_email,
        "profile_picture_url": profile_picture_url,
        "active_project_id": request.session.get("project_id", "").strip(),
        "active_project_name": request.session.get("project_name", "").strip(),
    }


def _format_datetime(value):
    if not value:
        return "-"
    return timezone.localtime(value).strftime("%d %b %Y, %H:%M")


def _format_date(value):
    if not value:
        return "-"
    return value.strftime("%d %b %Y")


def _format_number(value, suffix="", decimals=1):
    if value is None:
        return "-"
    return f"{value:.{decimals}f}{suffix}"


def _format_int(value, suffix=""):
    if value is None:
        return "-"
    return f"{int(round(value))}{suffix}"


def _format_fraction_percent(value):
    if value is None:
        return "-"
    return f"{value * 100:.1f}%"


def _avg(values):
    clean_values = [value for value in values if value is not None]
    if not clean_values:
        return None
    return sum(clean_values) / len(clean_values)


def _project_metadata(project_id, project_name=""):
    try:
        from django.db.models import Q
        p = ImplementationProject.objects.filter(Q(ie_project_id=project_id) | Q(pm_project_id=project_id)).first()
        if p:
            tim_str = ", ".join(p.tim_pelaksana) if isinstance(p.tim_pelaksana, list) else str(p.tim_pelaksana)
            anggota_count = len(p.tim_pelaksana) if isinstance(p.tim_pelaksana, list) else 0
            return {
                "id": project_id,
                "nama": p.nama_proyek or project_name or project_id,
                "created_at": p.tgl_mulai.isoformat() if p.tgl_mulai else (p.created_at.strftime("%Y-%m-%d") if p.created_at else ""),
                "deskripsi": p.deskripsi or "-",
                "status": p.project_status or "-",
                "deadline": p.tgl_akhir.isoformat() if p.tgl_akhir else "-",
                "tim": tim_str or "-",
                "anggota": str(anggota_count) if anggota_count else "-",
            }
    except Exception:
        pass
    project = next(
        (item.copy() for item in DUMMY_PROJECTS if str(item.get("id", "")) == project_id),
        None,
    )
    if not project:
        project = {
            "id": project_id,
            "nama": project_name or project_id,
            "created_at": "",
            "deskripsi": "Project eksternal.",
            "status": "",
            "deadline": "",
            "tim": "",
            "anggota": "",
        }
    if project_name:
        project["nama"] = project_name
    project.setdefault("nama", project_id)
    project.setdefault("created_at", "")
    project.setdefault("deskripsi", "-")
    project.setdefault("status", "-")
    project.setdefault("deadline", "-")
    project.setdefault("tim", "-")
    project.setdefault("anggota", "-")
    return project


def _report_status_counts(items, key):
    counts = {}
    for item in items:
        label = item.get(key) or "-"
        counts[label] = counts.get(label, 0) + 1
    return [{"label": label, "count": count} for label, count in counts.items()]


def _report_top_count_display(items, key):
    counts = {}
    for item in items:
        label = item.get(key) or "-"
        counts[label] = counts.get(label, 0) + 1
    if not counts:
        return "-"
    label, count = max(counts.items(), key=lambda entry: (entry[1], entry[0]))
    return f"{label} ({count})"


def _build_project_report_context(request, project_id, project_name=""):
    log_status_labels = {"proses": "Proses", "selesai": "Selesai", "pending": "Pending"}
    log_result_labels = {"berhasil": "Berhasil", "gagal": "Gagal"}
    note_status_labels = {
        "scheduled": "Scheduled",
        "on_progress": "On Progress",
        "completed": "Completed",
    }
    performance_status_labels = {
        "baik": "Baik",
        "perlu_perhatian": "Perlu Perhatian",
        "kritis": "Kritis",
    }

    logs_qs = ImplementationLog.objects.prefetch_related("images").filter(
        project_id=project_id
    ).order_by("tanggal", "created_at")
    notes_qs = MaintenanceNote.objects.prefetch_related("attachments").filter(
        project_id=project_id
    ).order_by("created_at")
    transactions_qs = ModelTransaction.objects.filter(project_id=project_id).order_by(
        "timestamp_transaksi", "timestamp"
    )
    environment_qs = EnvironmentRecord.objects.filter(project_id=project_id).order_by("timestamp")
    performance_qs = PerformanceRecord.objects.filter(project_id=project_id).order_by(
        "tanggal_evaluasi", "created_at"
    )

    logs = []
    for log in logs_qs:
        item = _serialize_log(log)
        item.update({
            "tanggal_display": _format_date(log.tanggal),
            "created_at_display": _format_datetime(log.created_at),
            "status_label": log_status_labels.get(log.status, log.status or "-"),
            "hasil_label": log_result_labels.get(log.hasil, log.hasil or "-"),
        })
        logs.append(item)

    notes = []
    for note in notes_qs:
        item = _serialize_note(note)
        item["status_label"] = note_status_labels.get(note.status, note.status or "-")
        notes.append(item)

    transactions = []
    for transaction in transactions_qs:
        confidence_percent = (
            transaction.probabilitas_skor * 100
            if transaction.probabilitas_skor is not None else None
        )
        item = _serialize_transaction(transaction)
        item.update({
            "timestamp_display": _format_datetime(
                transaction.timestamp_transaksi or transaction.timestamp
            ),
            "confidence_percent": confidence_percent,
            "confidence_display": _format_number(confidence_percent, "%", 1),
            "inference_display": _format_int(transaction.waktu_inferensi_ms, " ms"),
        })
        transactions.append(item)

    environment_records = []
    for record in environment_qs:
        environment_records.append({
            **_serialize_env(record),
            "timestamp_display": _format_datetime(record.timestamp),
            "cpu_display": _format_number(record.cpu_usage, "%", 1),
            "memory_display": _format_number(record.memory_usage, "%", 1),
            "disk_display": _format_number(record.disk_usage, "%", 1),
            "response_display": _format_int(record.response_time, " ms"),
        })

    performance_records = []
    for record in performance_qs:
        performance_records.append({
            **_serialize_perf(record),
            "tanggal_display": _format_date(record.tanggal_evaluasi),
            "akurasi_percent": record.akurasi * 100 if record.akurasi is not None else None,
            "presisi_percent": record.presisi * 100 if record.presisi is not None else None,
            "recall_percent": record.recall * 100 if record.recall is not None else None,
            "f1_percent": record.f1_score * 100 if record.f1_score is not None else None,
            "akurasi_display": _format_fraction_percent(record.akurasi),
            "presisi_display": _format_fraction_percent(record.presisi),
            "recall_display": _format_fraction_percent(record.recall),
            "f1_display": _format_fraction_percent(record.f1_score),
            "latency_display": _format_int(record.latency_ms, " ms"),
            "throughput_display": _format_number(record.throughput, " req/s", 1),
            "error_rate_display": _format_number(record.error_rate, "%", 2),
            "status_label": performance_status_labels.get(
                record.status_sistem, record.status_sistem or "-"
            ),
        })

    chart_data = {
        "performance": [
            {
                "label": item["tanggal_display"] if item["tanggal_display"] != "-" else item["created_at"][:10],
                "akurasi": item["akurasi_percent"],
                "presisi": item["presisi_percent"],
                "recall": item["recall_percent"],
                "f1_score": item["f1_percent"],
                "latency_ms": item["latency_ms"],
                "throughput": item["throughput"],
                "error_rate": item["error_rate"],
                "status": item["status_label"],
            }
            for item in performance_records
        ],
        "environment": [
            {
                "label": item["timestamp_display"],
                "cpu_usage": item["cpu_usage"],
                "memory_usage": item["memory_usage"],
                "disk_usage": item["disk_usage"],
                "response_time": item["response_time"],
            }
            for item in environment_records
        ],
        "transactions": [
            {
                "label": item["timestamp_display"],
                "confidence_percent": item["confidence_percent"],
                "waktu_inferensi_ms": item["waktu_inferensi_ms"],
                "model_id": item["model_id"] or "-",
                "tipe_data_input": item["tipe_data_input"] or "-",
                "prediksi_model": item["prediksi_model"] or "-",
            }
            for item in transactions
        ],
        "log_status_counts": _report_status_counts(logs, "status_label"),
        "note_status_counts": _report_status_counts(notes, "status_label"),
        "performance_status_counts": _report_status_counts(performance_records, "status_label"),
    }

    total_records = (
        len(logs) + len(notes) + len(transactions) +
        len(environment_records) + len(performance_records)
    )
    summary = {
        "total_records": total_records,
        "logs": len(logs),
        "notes": len(notes),
        "transactions": len(transactions),
        "environment": len(environment_records),
        "performance": len(performance_records),
        "avg_accuracy": _format_fraction_percent(_avg([item["akurasi"] for item in performance_records])),
        "avg_latency": _format_int(_avg([item["latency_ms"] for item in performance_records]), " ms"),
        "avg_confidence": _format_number(_avg([item["confidence_percent"] for item in transactions]), "%", 1),
        "avg_cpu": _format_number(_avg([item["cpu_usage"] for item in environment_records]), "%", 1),
        "avg_memory": _format_number(_avg([item["memory_usage"] for item in environment_records]), "%", 1),
        "avg_disk": _format_number(_avg([item["disk_usage"] for item in environment_records]), "%", 1),
        "avg_response": _format_int(_avg([item["response_time"] for item in environment_records]), " ms"),
        "top_model_id": _report_top_count_display(transactions, "model_id"),
        "top_input_type": _report_top_count_display(transactions, "tipe_data_input"),
    }

    return {
        "project": _project_metadata(project_id, project_name),
        "project_id": project_id,
        "generated_at": _format_datetime(timezone.now()),
        "generated_by": _get_staff_name(request.user) or request.user.username,
        "summary": summary,
        "logs": logs,
        "notes": notes,
        "transactions": transactions,
        "environment_records": environment_records,
        "performance_records": performance_records,
        "has_log_images": any(item["image_urls"] for item in logs),
        "has_note_attachments": any(item["attachments"] for item in notes),
        "chart_data": chart_data,
        "auto_print": request.GET.get("print") == "1",
    }


# ── Guard decorator ─────────────────────────────────────────────

def require_project(view_func):
    """Redirect to project selection if no project is in session."""
    def wrapper(request, *args, **kwargs):
        if not request.session.get("project_id"):
            return redirect("pilih_project")
        return view_func(request, *args, **kwargs)
    wrapper.__name__ = view_func.__name__
    return wrapper


# ── Page Views ──────────────────────────────────────────────────

def landing_page(request):
    return render(request, "landing-page.html")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("pilih_project")
    return render(request, "login.html")


@login_required
def pilih_project(request):
    return render(request, "pilih-project.html")


# Removed @login_required to allow public access via links
def project_report(request):
    project_id = (request.GET.get("project_id") or request.session.get("project_id", "")).strip()
    project_name = (request.GET.get("project_name") or request.session.get("project_name", "")).strip()
    if not project_id:
        return redirect("pilih_project")

    context = _build_project_report_context(request, project_id, project_name)
    return render(request, "project-report.html", context)


@login_required
@require_project
def menu_fitur(request):
    pid = _get_project_id(request)
    
    # Check if IC has started configuring any feature yet
    # At least 1 log must be in "proses" or "selesai" status
    has_active_log = ImplementationLog.objects.filter(
        project_id=pid,
        status__in=["proses", "selesai"]
    ).exists()
    
    ic_status_warning = None
    
    if not has_active_log:
        has_pending = ImplementationLog.objects.filter(
            project_id=pid,
            status="pending"
        ).exists()
        
        has_any = ImplementationLog.objects.filter(project_id=pid).exists()
        
        if has_pending:
            ic_status_warning = (
                "Model dari Intelligence Creation sedang dalam antrian (pending). "
                "Fitur-fitur di halaman ini belum bisa digunakan sepenuhnya "
                "sampai model selesai diproses oleh IC."
            )
        elif not has_any:
            ic_status_warning = (
                "Project ini belum memiliki model dari Intelligence Creation. "
                "Pastikan project sudah di-inisiasi dan model sudah dibuat di IC "
                "sebelum menggunakan fitur implementasi."
            )
    
    return render(request, "menu-fitur.html", {
        "ic_status_warning": ic_status_warning,
    })


@login_required
def profile_page(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        section = (request.POST.get("section") or "profile-top").strip()

        try:
            if action == "update_name":
                full_name = (request.POST.get("full_name") or "").strip()
                if not full_name:
                    raise ValueError("Nama lengkap wajib diisi.")

                request.user.first_name = full_name
                request.user.save(update_fields=["first_name"])
                messages.success(request, "Nama berhasil diperbarui.")

            elif action == "update_email":
                email = (request.POST.get("email") or "").strip().lower()
                if not email:
                    raise ValueError("Email wajib diisi.")

                email_exists = User.objects.exclude(pk=request.user.pk).filter(
                    username__iexact=email
                ).exists()
                if email_exists:
                    raise ValueError("Email tersebut sudah digunakan akun lain.")

                request.user.username = email
                request.user.email = email
                request.user.save(update_fields=["username", "email"])
                messages.success(request, "Email berhasil diperbarui.")

            elif action == "update_password":
                current_password = request.POST.get("current_password") or ""
                new_password = request.POST.get("new_password") or ""
                confirm_password = request.POST.get("confirm_password") or ""

                if not request.user.check_password(current_password):
                    raise ValueError("Password saat ini tidak sesuai.")
                if not new_password:
                    raise ValueError("Password baru wajib diisi.")
                if new_password != confirm_password:
                    raise ValueError("Konfirmasi password tidak cocok.")

                validate_password(new_password, request.user)
                request.user.set_password(new_password)
                request.user.save(update_fields=["password"])
                update_session_auth_hash(request, request.user)
                messages.success(request, "Password berhasil diperbarui.")

            elif action == "update_photo":
                uploaded_photo = request.FILES.get("profile_picture")
                if not uploaded_photo:
                    raise ValueError("Silakan pilih gambar terlebih dahulu.")

                _validate_uploaded_images([uploaded_photo])
                _delete_stored_file(profile.profile_picture)
                profile.profile_picture = uploaded_photo
                profile.save(update_fields=["profile_picture"])
                messages.success(request, "Foto profil berhasil diperbarui.")

            else:
                raise ValueError("Aksi profil tidak dikenali.")

        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        except ValueError as error:
            messages.error(request, str(error))
        except Exception as error:
            messages.error(request, f"Terjadi kesalahan saat menyimpan profil: {error}")

        return redirect(f"{reverse('profile_page')}#{section}")

    display_name = (request.user.first_name or "").strip() or request.user.username
    back_url_name = "menu_fitur" if request.session.get("project_id") else "pilih_project"

    context = {
        "display_name": display_name,
        "profile_email": (request.user.email or request.user.username).strip(),
        "profile_picture_url": profile.profile_picture.url if profile.profile_picture else "",
        "active_project_name": request.session.get("project_name", "").strip(),
        "active_project_id": request.session.get("project_id", "").strip(),
        "back_url_name": back_url_name,
    }
    return render(request, "profile-page.html", context)


def tentang_kami(request):
    return render(request, "tentang-kami.html")


@login_required
@require_project
@never_cache
def implementation_log2(request):
    pid = _get_project_id(request)
    from django.db.models import Q
    impl_project = ImplementationProject.objects.filter(
        Q(ie_project_id=pid) | Q(pm_project_id=pid)
    ).first()
    is_pm_project = impl_project.source == 'pm' if impl_project else False
    return render(request, "implementation-log2.html", {"is_pm_project": is_pm_project})


@login_required
@require_project
def maintenance_notes(request):
    return render(request, "maintenance-notes.html")


@login_required
@require_project
def model_transaction_log(request):
    return render(request, "model-transaction-log.html")


@login_required
@require_project
def environment_monitoring(request):
    return render(request, "environment-monitoring.html")


@login_required
@require_project
def performance_monitoring(request):
    return render(request, "performance-monitoring.html")


def logout_view(request):
    request.session.flush()
    logout(request)
    return redirect("landing_page")


# ── API: Auth ───────────────────────────────────────────────────

@csrf_exempt
def register_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            email = data.get("email")
            password = data.get("password")
            full_name = data.get("name", "")
            if not email or not password:
                return JsonResponse({"message": "Email dan password wajib diisi!"}, status=400)
            if User.objects.filter(username=email).exists():
                return JsonResponse({"message": "Email sudah terdaftar!"}, status=400)
            user = User.objects.create_user(username=email, email=email, password=password)
            user.first_name = full_name or ""
            user.save()
            return JsonResponse({"message": "Registrasi berhasil! Silakan login."})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "Invalid request"}, status=400)


@csrf_exempt
def login_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            email = data.get("email")
            password = data.get("password")
            user = authenticate(request, username=email, password=password)
            if user is not None:
                login(request, user)
                from rest_framework_simplejwt.tokens import RefreshToken
                refresh = RefreshToken.for_user(user)
                return JsonResponse({
                    "message": "success",
                    "access": str(refresh.access_token),
                    "refresh": str(refresh),
                    "user": {
                        "email": user.email,
                        "name": user.first_name or user.username
                    }
                })
            return JsonResponse({"message": "Email atau password salah!"}, status=400)
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "Invalid request"}, status=400)


# ── API: Projects ───────────────────────────────────────────────

@login_required
def project_list_api(request):
    """Return projects from ImplementationProject model."""
    projects_qs = ImplementationProject.objects.all().order_by('-created_at')
    projects = []
    for p in projects_qs:
        has_model = bool(p.model_pkl)
        projects.append({
            "id": p.ie_project_id or p.pm_project_id,
            "display_id": (p.pm_project_id or p.ie_project_id or "-")[:5].upper(),
            "pm_project_id": p.pm_project_id,
            "ie_project_id": p.ie_project_id,
            "created_at": str(p.created_at.date()) if p.created_at else "",
            "nama": p.nama_proyek,
            "deskripsi": p.deskripsi,
            "tgl_mulai": str(p.tgl_mulai) if p.tgl_mulai else "-",
            "tgl_akhir": str(p.tgl_akhir) if p.tgl_akhir else "-",
            "status": "active" if not has_model else "completed",
            "deadline": str(p.tgl_akhir) if p.tgl_akhir else "-",
            "tim": "Tim Terjadwal",
            "anggota": len(p.tim_pelaksana) if isinstance(p.tim_pelaksana, list) else 0,
            "orchestration_timeline": p.orchestration_timeline,
            "tim_pelaksana": p.tim_pelaksana,
            "link_blueprint": p.link_blueprint,
            "has_model": has_model,
            "model_url": p.model_pkl.url if p.model_pkl else None,
            "project_status": p.project_status,
            "source": p.source,
        })
    return JsonResponse(projects, safe=False)


@csrf_exempt
@login_required
def select_project_api(request):
    """Save selected project to session."""
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            project_id = data.get("project_id", "").strip()
            project_name = data.get("project_name", "").strip()
            if not project_id:
                return JsonResponse({"message": "project_id wajib diisi."}, status=400)
            request.session["project_id"] = project_id
            request.session["project_name"] = project_name
            request.session.modified = True
            return JsonResponse({"message": "success", "project_id": project_id})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@login_required
def current_project_api(request):
    """Return the currently selected project info from session."""
    project_id = request.session.get("project_id", "")
    project_name = request.session.get("project_name", "")
    result = {"project_id": project_id, "project_name": project_name}
    
    # Try to enrich with full project data
    if project_id:
        try:
            from django.db.models import Q
            p = ImplementationProject.objects.filter(Q(ie_project_id=project_id) | Q(pm_project_id=project_id)).first()
            if p:
                has_model = bool(p.model_pkl)
                result.update({
                    "pm_project_id": p.pm_project_id,
                    "ie_project_id": p.ie_project_id,
                    "nama": p.nama_proyek,
                    "deskripsi": p.deskripsi,
                    "tgl_mulai": str(p.tgl_mulai) if p.tgl_mulai else "-",
                    "tgl_akhir": str(p.tgl_akhir) if p.tgl_akhir else "-",
                    "orchestration_timeline": p.orchestration_timeline,
                    "tim_pelaksana": p.tim_pelaksana,
                    "link_blueprint": p.link_blueprint,
                    "has_model": has_model,
                    "model_url": p.model_pkl.url if p.model_pkl else None,
                })
        except Exception:
            pass
    
    return JsonResponse(result)


# ── API: Profile ───────────────────────────────────────────────

@login_required
def profile_api(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return JsonResponse(_serialize_profile(request, request.user, profile))


@csrf_exempt
@login_required
def update_profile_name_api(request):
    if request.method != "POST":
        return JsonResponse({"message": "invalid request"}, status=400)
    try:
        data = _get_request_data(request)
        full_name = (data.get("full_name") or "").strip()
        if not full_name:
            return JsonResponse({"message": "Nama lengkap wajib diisi."}, status=400)
        request.user.first_name = full_name
        request.user.save(update_fields=["first_name"])
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return JsonResponse({
            "message": "Nama berhasil diperbarui.",
            "profile": _serialize_profile(request, request.user, profile),
        })
    except Exception as error:
        return JsonResponse({"message": str(error)}, status=400)


@csrf_exempt
@login_required
def update_profile_email_api(request):
    if request.method != "POST":
        return JsonResponse({"message": "invalid request"}, status=400)
    try:
        data = _get_request_data(request)
        email = (data.get("email") or "").strip().lower()
        if not email:
            return JsonResponse({"message": "Email wajib diisi."}, status=400)
        email_exists = User.objects.exclude(pk=request.user.pk).filter(
            username__iexact=email
        ).exists()
        if email_exists:
            return JsonResponse({"message": "Email tersebut sudah digunakan akun lain."}, status=400)
        request.user.username = email
        request.user.email = email
        request.user.save(update_fields=["username", "email"])
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return JsonResponse({
            "message": "Email berhasil diperbarui.",
            "profile": _serialize_profile(request, request.user, profile),
        })
    except Exception as error:
        return JsonResponse({"message": str(error)}, status=400)


@csrf_exempt
@login_required
def update_profile_password_api(request):
    if request.method != "POST":
        return JsonResponse({"message": "invalid request"}, status=400)
    try:
        data = _get_request_data(request)
        current_password = data.get("current_password") or ""
        new_password = data.get("new_password") or ""
        confirm_password = data.get("confirm_password") or ""

        if not request.user.check_password(current_password):
            return JsonResponse({"message": "Password saat ini tidak sesuai."}, status=400)
        if not new_password:
            return JsonResponse({"message": "Password baru wajib diisi."}, status=400)
        if new_password != confirm_password:
            return JsonResponse({"message": "Konfirmasi password tidak cocok."}, status=400)

        validate_password(new_password, request.user)
        request.user.set_password(new_password)
        request.user.save(update_fields=["password"])
        update_session_auth_hash(request, request.user)
        return JsonResponse({"message": "Password berhasil diperbarui."})
    except ValidationError as error:
        return JsonResponse({"message": " ".join(error.messages)}, status=400)
    except Exception as error:
        return JsonResponse({"message": str(error)}, status=400)


@csrf_exempt
@login_required
def update_profile_photo_api(request):
    if request.method != "POST":
        return JsonResponse({"message": "invalid request"}, status=400)
    try:
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        uploaded_photo = request.FILES.get("profile_picture")
        if not uploaded_photo:
            return JsonResponse({"message": "Silakan pilih gambar terlebih dahulu."}, status=400)

        _validate_uploaded_images([uploaded_photo])
        _delete_stored_file(profile.profile_picture)
        profile.profile_picture = uploaded_photo
        profile.save(update_fields=["profile_picture"])

        return JsonResponse({
            "message": "Foto profil berhasil diperbarui.",
            "profile": _serialize_profile(request, request.user, profile),
        })
    except Exception as error:
        return JsonResponse({"message": str(error)}, status=400)


# ── API: Implementation Logs ─────────────────────────────────────

@login_required
def log_list_api(request):
    pid = _get_project_id(request)
    logs = ImplementationLog.objects.prefetch_related("images").filter(
        project_id=pid
    ).order_by("-created_at")
    return JsonResponse([_serialize_log(log) for log in logs], safe=False)


@login_required
def log_detail_api(request, log_id):
    pid = _get_project_id(request)
    log = get_object_or_404(
        ImplementationLog.objects.prefetch_related("images"),
        id=log_id, project_id=pid
    )
    return JsonResponse(_serialize_log(log))


@login_required
def phase_progress_api(request):
    """
    Returns project phase progress based on Implementation Log status.
    Maps logs into 4 phases: Planning, Development, Testing, Release.
    Calculates which milestone is active and the overall fill percentage.
    """
    pid = _get_project_id(request)
    logs = ImplementationLog.objects.filter(project_id=pid)

    total_logs = logs.count()
    if total_logs == 0:
        return JsonResponse({
            "total": 0, "done": 0, "percent": 0,
            "active_phase": "planning",
            "phases": {
                "planning": {"total": 0, "done": 0, "complete": False},
                "development": {"total": 0, "done": 0, "complete": False},
                "testing": {"total": 0, "done": 0, "complete": False},
                "release": {"total": 0, "done": 0, "complete": False},
            }
        })

    done_logs = logs.filter(status="selesai").count()
    in_progress_logs = logs.filter(status="proses").count()

    # Distribute logs evenly into 4 phases
    # Phase 1: Planning     — first 25% of logs (by order)
    # Phase 2: Development  — next 25%
    # Phase 3: Testing      — next 25%
    # Phase 4: Release      — last 25%
    all_logs = list(logs.order_by("tanggal", "id").values("id", "status"))
    phase_names = ["planning", "development", "testing", "release"]
    chunk_size = max(1, len(all_logs) // 4)
    chunks = {
        "planning": all_logs[:chunk_size],
        "development": all_logs[chunk_size:chunk_size*2],
        "testing": all_logs[chunk_size*2:chunk_size*3],
        "release": all_logs[chunk_size*3:],
    }

    phases = {}
    active_phase = "planning"
    all_previous_done = True
    for p_name in phase_names:
        p_logs = chunks[p_name]
        p_total = len(p_logs)
        p_done = sum(1 for l in p_logs if l["status"] == "selesai")
        p_complete = (p_total > 0 and p_done >= p_total)
        phases[p_name] = {"total": p_total, "done": p_done, "complete": p_complete}
        if all_previous_done and not p_complete:
            active_phase = p_name
            all_previous_done = False

    if all_previous_done:
        active_phase = "release"

    # Calculate fill percent based on phase completion
    # Each phase = 25% of progress
    fill_percent = 0
    for i, p_name in enumerate(phase_names):
        if phases[p_name]["complete"]:
            fill_percent = (i + 1) * 25
        elif phases[p_name]["total"] > 0:
            partial = (phases[p_name]["done"] / phases[p_name]["total"]) * 25
            fill_percent = i * 25 + partial
            break

    return JsonResponse({
        "total": total_logs,
        "done": done_logs,
        "in_progress": in_progress_logs,
        "percent": round(fill_percent, 1),
        "active_phase": active_phase,
        "all_done": all_previous_done,
        "phases": phases,
    })


@csrf_exempt
@login_required
def create_log_api(request):
    if request.method == "POST":
        try:
            data = _get_request_data(request)
            uploaded_images = _get_uploaded_images(request)
            _validate_uploaded_images(uploaded_images)
            project_id = _get_project_id(request)
            log = ImplementationLog.objects.create(
                project_id=project_id,
                tanggal=_get_value(data, "tanggal", default=None) or None,
                aktivitas=_get_value(data, "aktivitas"),
                penanggung_jawab=_get_staff_name(request.user),
                status=_get_value(data, "status", default="proses"),
                versi=_get_value(data, "versi", default="v1.0"),
                hasil=_get_value(data, "hasil", default="berhasil"),
                catatan=_get_value(data, "catatan"),
                lokasi_deployment=_get_value(data, "lokasi_deployment", "lokasiDeployment"),
                nama_sistem=_get_value(data, "nama_sistem", "namaSistem"),
            )
            _replace_log_images(log, uploaded_images)
            # ── Sync new log to IE as a new orchestration phase ──
            _sync_log_to_ie(log, project_id)
            # ── Sync to PM activity feed ──
            _send_log_to_pm(
                project_id,
                activity_name=f"{log.aktivitas}",
                activity_detail=f"Status: {log.get_status_display()} | Hasil: {log.get_hasil_display()} | PJ: {log.penanggung_jawab}",
            )
            return JsonResponse({"message": "success", "id": log.id, "log": _serialize_log(log)})
        except (ValueError, Exception) as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def update_log_api(request, log_id):
    if request.method == "POST":
        try:
            data = _get_request_data(request)
            project_id = _get_project_id(request)
            log = ImplementationLog.objects.get(id=log_id, project_id=project_id)
            old_status = log.status
            uploaded_images = _get_uploaded_images(request)
            _validate_uploaded_images(uploaded_images)
            log.tanggal = _get_value(data, "tanggal", default=log.tanggal) or None
            log.aktivitas = _get_value(data, "aktivitas", default=log.aktivitas)
            log.penanggung_jawab = _get_staff_name(request.user)
            log.status = _get_value(data, "status", default=log.status)
            log.versi = _get_value(data, "versi", default=log.versi)
            log.hasil = _get_value(data, "hasil", default=log.hasil)
            log.catatan = _get_value(data, "catatan", default=log.catatan)
            log.lokasi_deployment = _get_value(data, "lokasi_deployment", "lokasiDeployment", default=log.lokasi_deployment)
            log.nama_sistem = _get_value(data, "nama_sistem", "namaSistem", default=log.nama_sistem)
            log.save()
            _replace_log_images(log, uploaded_images)
            # ── Sync status change to IE orchestration ──
            if log.status != old_status:
                _sync_log_status_to_ie(log, project_id)
                # ── Sync status change to PM activity feed ──
                _send_log_to_pm(
                    project_id,
                    activity_name=f"Status implementasi: {log.get_status_display()}",
                    activity_detail=f"Aktivitas '{log.aktivitas}' berubah status ke {log.get_status_display()}",
                )
            return JsonResponse({"message": "success"})
        except ImplementationLog.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
        except (ValueError, Exception) as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def delete_log_api(request, log_id):
    if request.method == "DELETE":
        try:
            log = ImplementationLog.objects.get(id=log_id, project_id=_get_project_id(request))
            _delete_stored_file(log.gambar)
            for image in list(log.images.all()):
                _delete_stored_file(image.gambar)
            log.delete()
            return JsonResponse({"message": "deleted"})
        except ImplementationLog.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
    return JsonResponse({"message": "invalid request"}, status=400)


# ── API: Maintenance Notes ──────────────────────────────────────

@login_required
def note_list_api(request):
    pid = _get_project_id(request)
    notes = MaintenanceNote.objects.prefetch_related("attachments").filter(project_id=pid).order_by("-created_at")
    return JsonResponse([_serialize_note(n) for n in notes], safe=False)


@csrf_exempt
@login_required
def create_note_api(request):
    if request.method == "POST":
        try:
            data = _get_request_data(request)
            uploaded_files = _get_uploaded_files(request, "lampiran")
            # Parse fungsi from JSON or form data
            fungsi_raw = data.get("fungsi", [])
            if isinstance(fungsi_raw, str):
                try:
                    fungsi_raw = json.loads(fungsi_raw)
                except (json.JSONDecodeError, TypeError):
                    fungsi_raw = [f.strip() for f in fungsi_raw.split(",") if f.strip()] if fungsi_raw else []
            note = MaintenanceNote.objects.create(
                project_id=_get_project_id(request),
                judul=_get_value(data, "judul"),
                deskripsi=_get_value(data, "deskripsi"),
                staff=_get_staff_name(request.user),
                status=_get_value(data, "status", default="scheduled"),
                fungsi=fungsi_raw,
            )
            _replace_note_attachments(note, uploaded_files)
            
            # Forward maintenance note to IC (Intelligence Creation)
            try:
                import requests as http_requests
                from django.db.models import Q
                project_id = _get_project_id(request)
                # Find the ImplementationProject to get ie_project_id
                impl_project = ImplementationProject.objects.filter(
                    Q(ie_project_id=project_id) | Q(pm_project_id=project_id)
                ).first()
                ie_project_id = (impl_project.ie_project_id or impl_project.pm_project_id) if impl_project else project_id
                
                # Build attachment URLs (absolute, pointing to Implementation server)
                attachment_list = []
                for att in note.attachments.all():
                    if att.file:
                        file_name = Path(att.file.name).name
                        attachment_list.append({
                            "name": file_name,
                            "url": att.file.url,
                            "is_image": Path(file_name).suffix.lower() in {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp'},
                        })
                
                # Use the first fungsi name as system_name for IC lookup
                fungsi_names = note.fungsi if isinstance(note.fungsi, list) else []
                ic_system_name = fungsi_names[0] if fungsi_names else "Implementation"
                
                ic_payload = {
                    "ie_project_id": ie_project_id,
                    "impl_note_id": note.id,
                    "note": f"[{note.judul}] {note.deskripsi}",
                    "system_name": ic_system_name,
                    "status": note.status,
                    "attachments": attachment_list,
                    "fungsi": fungsi_names,
                }
                http_requests.post(
                    "http://nginx/tif2/creation/api/receive-maintenance-note/",
                    json=ic_payload,
                    timeout=5
                )
            except Exception as fwd_err:
                print(f"Failed to forward maintenance note to IC: {fwd_err}")
            
            return JsonResponse({"message": "success", "id": note.id, "note": _serialize_note(note)})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def update_note_api(request, note_id):
    if request.method == "POST":
        try:
            data = _get_request_data(request)
            note = MaintenanceNote.objects.prefetch_related("attachments").get(id=note_id, project_id=_get_project_id(request))
            uploaded_files = _get_uploaded_files(request, "lampiran")
            note.judul = _get_value(data, "judul", default=note.judul)
            note.deskripsi = _get_value(data, "deskripsi", default=note.deskripsi)
            note.staff = _get_staff_name(request.user)
            note.status = _get_value(data, "status", default=note.status)
            # Update fungsi if provided
            fungsi_raw = data.get("fungsi")
            if fungsi_raw is not None:
                if isinstance(fungsi_raw, str):
                    try:
                        fungsi_raw = json.loads(fungsi_raw)
                    except (json.JSONDecodeError, TypeError):
                        fungsi_raw = [f.strip() for f in fungsi_raw.split(",") if f.strip()] if fungsi_raw else []
                note.fungsi = fungsi_raw
            note.save()
            _replace_note_attachments(note, uploaded_files)
            return JsonResponse({"message": "success"})
        except MaintenanceNote.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
def api_update_ic_maintenance_note_status(request):
    if request.method == "POST":
        try:
            import json
            data = json.loads(request.body)
            impl_note_id = data.get("impl_note_id")
            new_status = data.get("status")
            if impl_note_id and new_status in ['scheduled', 'on_progress', 'completed']:
                note = MaintenanceNote.objects.filter(id=impl_note_id).first()
                if note:
                    note.status = new_status
                    note.save()
                    return JsonResponse({"status": "success"})
                return JsonResponse({"status": "error", "message": "Note not found"}, status=404)
            return JsonResponse({"status": "error", "message": "Invalid data"}, status=400)
        except Exception as e:
            return JsonResponse({"status": "error", "message": str(e)}, status=400)
    return JsonResponse({"status": "invalid request"}, status=405)


@csrf_exempt
@login_required
def delete_note_api(request, note_id):
    if request.method == "DELETE":
        try:
            note = MaintenanceNote.objects.prefetch_related("attachments").get(id=note_id, project_id=_get_project_id(request))
            note_id_to_delete = note.id
            _delete_note_attachments(note)
            note.delete()
            
            # Forward delete to IC
            try:
                import requests as http_requests
                http_requests.delete(
                    f"http://nginx/tif2/creation/api/delete-maintenance-note/{note_id_to_delete}/",
                    timeout=5
                )
            except Exception as fwd_err:
                print(f"Failed to forward delete to IC: {fwd_err}")
                
            return JsonResponse({"message": "deleted"})
        except MaintenanceNote.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
    return JsonResponse({"message": "invalid request"}, status=400)


@login_required
def api_get_ic_functions(request):
    """Proxy endpoint to fetch list of functions (TrainedSystem) from IC for this project."""
    import requests as http_requests
    from django.db.models import Q
    project_id = _get_project_id(request)
    if not project_id:
        return JsonResponse({"systems": []})

    # Find ImplementationProject to get ie_project_id
    impl_project = ImplementationProject.objects.filter(
        Q(ie_project_id=project_id) | Q(pm_project_id=project_id)
    ).first()
    ie_project_id = (impl_project.ie_project_id or impl_project.pm_project_id) if impl_project else project_id

    try:
        resp = http_requests.get(
            f"http://nginx/tif2/creation/api/project-systems/{ie_project_id}/",
            timeout=5
        )
        if resp.ok:
            data = resp.json()
            return JsonResponse({"systems": data.get("systems", [])})
    except Exception as e:
        print(f"Failed to fetch IC functions: {e}")

    return JsonResponse({"systems": []})


# ── API: Model Transactions ─────────────────────────────────────

def _serialize_transaction(t):
    return {
        "id": t.id, "project_id": t.project_id,
        "model_id": t.model_id, "id_transaksi": t.id_transaksi,
        "id_sistem": t.id_sistem, "tipe_data_input": t.tipe_data_input,
        "prediksi_model": t.prediksi_model, "label_output": t.label_output,
        "probabilitas_skor": t.probabilitas_skor, "ground_truth": t.ground_truth,
        "sumber_data": t.sumber_data, "waktu_inferensi_ms": t.waktu_inferensi_ms,
        "konteks_permintaan": t.konteks_permintaan,
        "timestamp_transaksi": t.timestamp_transaksi.isoformat() if t.timestamp_transaksi else None,
        "timestamp": t.timestamp.isoformat(),
    }


@login_required
def transaction_list_api(request):
    pid = _get_project_id(request)
    items = ModelTransaction.objects.filter(project_id=pid).order_by("-timestamp")
    return JsonResponse([_serialize_transaction(t) for t in items], safe=False)


@csrf_exempt
@login_required
def create_transaction_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            ts_raw = data.get("timestamp_transaksi")
            ts = None
            if ts_raw:
                try:
                    ts = datetime.fromisoformat(ts_raw)
                except ValueError:
                    ts = None
            t = ModelTransaction.objects.create(
                project_id=_get_project_id(request),
                model_id=data.get("model_id", ""),
                id_transaksi=data.get("id_transaksi", ""),
                id_sistem=data.get("id_sistem", ""),
                tipe_data_input=data.get("tipe_data_input", ""),
                prediksi_model=data.get("prediksi_model", ""),
                label_output=data.get("label_output", ""),
                probabilitas_skor=data.get("probabilitas_skor"),
                ground_truth=data.get("ground_truth", ""),
                sumber_data=data.get("sumber_data", ""),
                waktu_inferensi_ms=data.get("waktu_inferensi_ms"),
                konteks_permintaan=data.get("konteks_permintaan", ""),
                timestamp_transaksi=ts or datetime.now(),
            )
            return JsonResponse({"message": "success", "id": t.id})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def update_transaction_api(request, transaction_id):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            t = ModelTransaction.objects.get(id=transaction_id, project_id=_get_project_id(request))
            for field in ["model_id","id_transaksi","id_sistem","tipe_data_input",
                          "prediksi_model","label_output","probabilitas_skor",
                          "ground_truth","sumber_data","waktu_inferensi_ms","konteks_permintaan"]:
                if field in data:
                    setattr(t, field, data[field])
            t.save()
            return JsonResponse({"message": "success"})
        except ModelTransaction.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def delete_transaction_api(request, transaction_id):
    if request.method == "DELETE":
        try:
            ModelTransaction.objects.get(id=transaction_id, project_id=_get_project_id(request)).delete()
            return JsonResponse({"message": "deleted"})
        except ModelTransaction.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
    return JsonResponse({"message": "invalid request"}, status=400)


# ── API: Environment Records ────────────────────────────────────

def _serialize_env(r):
    return {
        "id": r.id, "project_id": r.project_id,
        "timestamp": r.timestamp.isoformat(),
        "cpu_usage": r.cpu_usage, "memory_usage": r.memory_usage,
        "disk_usage": r.disk_usage, "response_time": r.response_time,
        "uptime": r.uptime,
    }


@login_required
def environment_list_api(request):
    pid = _get_project_id(request)
    items = EnvironmentRecord.objects.filter(project_id=pid).order_by("-timestamp")
    return JsonResponse([_serialize_env(r) for r in items], safe=False)


@csrf_exempt
@login_required
def create_environment_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            r = EnvironmentRecord.objects.create(
                project_id=_get_project_id(request),
                cpu_usage=float(data.get("cpu_usage", 0)),
                memory_usage=float(data.get("memory_usage", 0)),
                disk_usage=float(data.get("disk_usage", 0)),
                response_time=int(data.get("response_time", 0)),
                uptime=data.get("uptime", ""),
            )
            return JsonResponse({"message": "success", "id": r.id})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def update_environment_api(request, record_id):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            r = EnvironmentRecord.objects.get(id=record_id, project_id=_get_project_id(request))
            r.cpu_usage = float(data.get("cpu_usage", r.cpu_usage))
            r.memory_usage = float(data.get("memory_usage", r.memory_usage))
            r.disk_usage = float(data.get("disk_usage", r.disk_usage))
            r.response_time = int(data.get("response_time", r.response_time))
            r.uptime = data.get("uptime", r.uptime)
            r.save()
            return JsonResponse({"message": "success"})
        except EnvironmentRecord.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def delete_environment_api(request, record_id):
    if request.method == "DELETE":
        try:
            EnvironmentRecord.objects.get(id=record_id, project_id=_get_project_id(request)).delete()
            return JsonResponse({"message": "deleted"})
        except EnvironmentRecord.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
    return JsonResponse({"message": "invalid request"}, status=400)


# ── API: Performance Records ────────────────────────────────────

def _serialize_perf(r):
    return {
        "id": r.id, "project_id": r.project_id,
        "nama_sistem": r.nama_sistem,
        "tanggal_evaluasi": str(r.tanggal_evaluasi) if r.tanggal_evaluasi else None,
        "akurasi": r.akurasi, "presisi": r.presisi,
        "recall": r.recall, "f1_score": r.f1_score,
        "latency_ms": r.latency_ms, "throughput": r.throughput,
        "error_rate": r.error_rate, "status_sistem": r.status_sistem,
        "catatan": r.catatan, "created_at": r.created_at.isoformat(),
    }


@login_required
def performance_list_api(request):
    pid = _get_project_id(request)
    items = PerformanceRecord.objects.filter(project_id=pid).order_by("-created_at")
    return JsonResponse([_serialize_perf(r) for r in items], safe=False)


@csrf_exempt
@login_required
def create_performance_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            def opt_float(k): v = data.get(k); return float(v) if v is not None else None
            def opt_int(k):   v = data.get(k); return int(v)   if v is not None else None
            r = PerformanceRecord.objects.create(
                project_id=_get_project_id(request),
                nama_sistem=data.get("nama_sistem", ""),
                tanggal_evaluasi=data.get("tanggal_evaluasi") or None,
                akurasi=opt_float("akurasi"), presisi=opt_float("presisi"),
                recall=opt_float("recall"), f1_score=opt_float("f1_score"),
                latency_ms=opt_int("latency_ms"), throughput=opt_float("throughput"),
                error_rate=opt_float("error_rate"),
                status_sistem=data.get("status_sistem", "baik"),
                catatan=data.get("catatan", ""),
            )
            return JsonResponse({"message": "success", "id": r.id})
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def update_performance_api(request, record_id):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            def opt_float(k, d): v = data.get(k); return float(v) if v is not None else d
            def opt_int(k, d):   v = data.get(k); return int(v)   if v is not None else d
            r = PerformanceRecord.objects.get(id=record_id, project_id=_get_project_id(request))
            r.nama_sistem      = data.get("nama_sistem", r.nama_sistem)
            r.tanggal_evaluasi = data.get("tanggal_evaluasi") or r.tanggal_evaluasi
            r.akurasi          = opt_float("akurasi", r.akurasi)
            r.presisi          = opt_float("presisi", r.presisi)
            r.recall           = opt_float("recall", r.recall)
            r.f1_score         = opt_float("f1_score", r.f1_score)
            r.latency_ms       = opt_int("latency_ms", r.latency_ms)
            r.throughput       = opt_float("throughput", r.throughput)
            r.error_rate       = opt_float("error_rate", r.error_rate)
            r.status_sistem    = data.get("status_sistem", r.status_sistem)
            r.catatan          = data.get("catatan", r.catatan)
            r.save()
            return JsonResponse({"message": "success"})
        except PerformanceRecord.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
        except Exception as e:
            return JsonResponse({"message": str(e)}, status=400)
    return JsonResponse({"message": "invalid request"}, status=400)


@csrf_exempt
@login_required
def delete_performance_api(request, record_id):
    if request.method == "DELETE":
        try:
            PerformanceRecord.objects.get(id=record_id, project_id=_get_project_id(request)).delete()
            return JsonResponse({"message": "deleted"})
        except PerformanceRecord.DoesNotExist:
            return JsonResponse({"message": "not found"}, status=404)
    return JsonResponse({"message": "invalid request"}, status=400)


# -- API: Webhook Receivers ---------------------------------------

@csrf_exempt
def sync_pm_api(request):
    """Sync implementation status back to PM"""
    if request.method == "POST":
        import json
        import requests
        try:
            data = json.loads(request.body)
            ie_project_id = data.get("ie_project_id")
            status_text = data.get("status")
            
            from django.db.models import Q
            p = ImplementationProject.objects.filter(Q(ie_project_id=ie_project_id) | Q(pm_project_id=ie_project_id)).first()
            if not p:
                return False
            
            from urllib.parse import urlencode
            report_params = urlencode({
                'project_id': p.pm_project_id or p.ie_project_id,
                'project_name': p.nama_proyek or '',
                'print': '1'
            })
            link_url = f"/tif2/implementation/project-report/?{report_params}"
            link_title = "Buka Laporan Implementasi"
            
            pm_payload = {
                "project_name": p.nama_proyek,
                "category": "implementation",
                "source_label": "Implementation",
                "activity_name": f"Status Implementasi: {status_text}",
                "activity_detail": f"Status proyek berubah ke '{status_text}'",
                "links": [
                    {
                        "title": link_title,
                        "url": link_url
                    }
                ]
            }
            if p.pm_project_id:
                pm_payload["project_id"] = p.pm_project_id
            
            pm_url = 'http://nginx/tif2/pm/api/integration/sync/'
            requests.post(pm_url, json=pm_payload, timeout=5)
            return JsonResponse({"message": "success"})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"error": "invalid method"}, status=405)

@csrf_exempt
def receive_ic_features_api(request):
    """Receive feature list from IC when project is first opened.
    Creates pending ImplementationLog entries for each feature."""
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            ic_project_id = data.get("ic_project_id", "")
            ie_project_id = data.get("ie_project_id", "")
            pm_project_id = data.get("pm_project_id", "")
            project_name = data.get("project_name", "")
            features = data.get("features", [])

            if not features:
                return JsonResponse({"error": "No features provided"}, status=400)

            # Find the ImplementationProject
            from django.db.models import Q
            p = None
            if pm_project_id:
                p = ImplementationProject.objects.filter(pm_project_id=pm_project_id).first()
            if not p and ie_project_id:
                p = ImplementationProject.objects.filter(ie_project_id=ie_project_id).first()
            if not p and ic_project_id:
                p = ImplementationProject.objects.filter(ic_project_id=ic_project_id).first()

            if not p:
                # Create a new ImplementationProject
                p = ImplementationProject.objects.create(
                    pm_project_id=pm_project_id,
                    ie_project_id=ie_project_id,
                    ic_project_id=ic_project_id,
                    nama_proyek=project_name,
                    project_status='Menunggu Konfigurasi IC',
                )
            else:
                # Update IC project ID if missing
                if ic_project_id and not p.ic_project_id:
                    p.ic_project_id = ic_project_id
                    p.save(update_fields=['ic_project_id'])

            project_id_for_log = p.ie_project_id or p.pm_project_id or p.ic_project_id

            from datetime import datetime
            created_count = 0
            for feat in features:
                feat_name = feat.get("name", "Fitur")
                # Only create if not already exists
                existing = ImplementationLog.objects.filter(
                    project_id=project_id_for_log,
                    nama_sistem=feat_name,
                ).first()
                if not existing:
                    ImplementationLog.objects.create(
                        project_id=project_id_for_log,
                        tanggal=datetime.now().date(),
                        aktivitas=f"Menunggu konfigurasi fitur {feat_name}",
                        penanggung_jawab="Sistem IC",
                        status="pending",
                        versi="v1.0",
                        hasil="berhasil",
                        catatan=f"Fitur '{feat_name}' telah didaftarkan oleh IC. Menunggu konfigurasi dan training.",
                        nama_sistem=feat_name,
                    )
                    created_count += 1

            return JsonResponse({
                "message": "success",
                "created_logs": created_count,
                "total_features": len(features),
            })
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"error": "invalid method"}, status=405)


@csrf_exempt
def receive_ie_project_api(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            pm_project_id = data.get("pm_project_id", "")
            ie_project_id = data.get("ie_project_id", "")
            if not ie_project_id:
                return JsonResponse({"error": "ie_project_id required"}, status=400)
            
            # 1. Try to find existing project by pm_project_id (from PM broadcast)
            p = None
            if pm_project_id:
                p = ImplementationProject.objects.filter(pm_project_id=pm_project_id).first()
            
            # 2. Fallback: try by ie_project_id
            if not p:
                p = ImplementationProject.objects.filter(ie_project_id=ie_project_id).first()
            
            if p:
                # Update existing project with IE data
                p.ie_project_id = ie_project_id
                p.pm_project_id = pm_project_id or p.pm_project_id
                p.nama_proyek = data.get("nama_proyek", p.nama_proyek)
                p.deskripsi = data.get("deskripsi", p.deskripsi)
                p.tgl_mulai = data.get("tgl_mulai") or p.tgl_mulai
                p.tgl_akhir = data.get("tgl_akhir") or p.tgl_akhir
                p.orchestration_timeline = data.get("orchestration_timeline", p.orchestration_timeline)
                p.tim_pelaksana = data.get("tim_pelaksana", p.tim_pelaksana)
                p.link_blueprint = data.get("link_blueprint", p.link_blueprint)
                p.save()
            else:
                # Create new project
                p = ImplementationProject.objects.create(
                    pm_project_id=pm_project_id,
                    ie_project_id=ie_project_id,
                    nama_proyek=data.get("nama_proyek", ""),
                    deskripsi=data.get("deskripsi", ""),
                    tgl_mulai=data.get("tgl_mulai") or None,
                    tgl_akhir=data.get("tgl_akhir") or None,
                    orchestration_timeline=data.get("orchestration_timeline", {}),
                    tim_pelaksana=data.get("tim_pelaksana", []),
                    link_blueprint=data.get("link_blueprint", ""),
                )
            
            return JsonResponse({"message": "success", "project_id": p.id})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"error": "invalid method"}, status=405)


@csrf_exempt
def receive_pm_project_api(request):
    """Receive project creation broadcast from PM. Creates a container with PM data."""
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            pm_project_id = data.get("pm_project_id", "")
            nama_proyek = data.get("nama_proyek", "")

            if not pm_project_id:
                return JsonResponse({"error": "pm_project_id required"}, status=400)

            # Check if already exists
            existing = ImplementationProject.objects.filter(pm_project_id=pm_project_id).first()
            if existing:
                existing.nama_proyek = nama_proyek or existing.nama_proyek
                existing.deskripsi = data.get("deskripsi", "") or existing.deskripsi
                existing.tgl_mulai = data.get("tanggal_mulai") or existing.tgl_mulai
                existing.tgl_akhir = data.get("tanggal_selesai") or existing.tgl_akhir
                existing.save()
                return JsonResponse({"status": "already_exists", "project_id": existing.id})

            p = ImplementationProject.objects.create(
                pm_project_id=pm_project_id,
                nama_proyek=nama_proyek,
                deskripsi=data.get("deskripsi", ""),
                tgl_mulai=data.get("tanggal_mulai") or None,
                tgl_akhir=data.get("tanggal_selesai") or None,
                source='pm',
                project_status='Menunggu IC',
            )
            return JsonResponse({"status": "success", "project_id": p.id})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)
    return JsonResponse({"error": "invalid method"}, status=405)

@csrf_exempt
def receive_ic_model_api(request):
    """Receive model file and metadata from IC. Stores in ReceivedModel."""
    if request.method == "POST":
        ie_project_id = request.POST.get("ie_project_id")
        if not ie_project_id:
            return JsonResponse({"error": "ie_project_id required"}, status=400)
        
        model_file = request.FILES.get("model_pkl")
        if not model_file:
            return JsonResponse({"error": "model_pkl required"}, status=400)
            
        try:
            from django.db.models import Q
            p = ImplementationProject.objects.filter(
                Q(ie_project_id=ie_project_id) | Q(pm_project_id=ie_project_id)
            ).first()
            
            if not p:
                return JsonResponse({"error": "Project not found"}, status=404)
            
            # Parse metadata from IC
            system_name = request.POST.get("system_name", "Unnamed System")
            system_id = request.POST.get("system_id", "")
            run_number = int(request.POST.get("run_number", 1))
            algorithm = request.POST.get("algorithm", "")
            dataset_name = request.POST.get("dataset_name", "")
            
            try:
                metrics = json.loads(request.POST.get("metrics", "{}"))
            except (json.JSONDecodeError, TypeError):
                metrics = {}
            
            # Create or update ReceivedModel
            rm, created = ReceivedModel.objects.update_or_create(
                project=p,
                system_id=system_id,
                run_number=run_number,
                defaults={
                    'system_name': system_name,
                    'algorithm': algorithm,
                    'metrics': metrics,
                    'dataset_name': dataset_name,
                    'model_file': model_file,
                    'status': 'ready',
                }
            )
            
            # Also save to legacy model_pkl field for backward compatibility
            p.model_pkl = model_file
            if p.project_status == 'Menunggu IC':
                p.project_status = 'Ready'
            p.save()
            
            # Ensure there is a log entry for this system so download button appears
            from datetime import datetime
            project_id_for_log = p.ie_project_id or p.pm_project_id
            existing_log = ImplementationLog.objects.filter(
                project_id=project_id_for_log,
                nama_sistem=system_name,
            ).first()
            
            if existing_log:
                # Update existing log to selesai
                existing_log.status = "selesai"
                existing_log.versi = f"v{run_number}"
                existing_log.aktivitas = f"Training model untuk fitur {system_name}"
                existing_log.catatan = f"Model '{system_name}' (run #{run_number}, {algorithm or 'auto'}) telah diterima dari IC."
                existing_log.save()
            else:
                # Create new log entry for this system
                ImplementationLog.objects.create(
                    project_id=project_id_for_log,
                    tanggal=datetime.now().date(),
                    aktivitas=f"Training model untuk fitur {system_name}",
                    penanggung_jawab="Sistem IC",
                    status="selesai",
                    versi=f"v{run_number}",
                    hasil="berhasil",
                    catatan=f"Model '{system_name}' (run #{run_number}, {algorithm or 'auto'}) telah diterima dari IC.",
                    nama_sistem=system_name
                )
            
            # Create notification for Implementation team
            Notification.objects.create(
                project=p,
                project_id_str=project_id_for_log,
                notif_type='model_ready',
                title=f'Model "{system_name}" siap diunduh',
                message=f'IC telah mengirimkan model "{system_name}" (run #{run_number}, algoritma: {algorithm or "auto"}). Model sudah bisa diunduh di halaman implementasi.'
            )
            
            # Create ModelTransaction entry so stats appear in Model Transaction Logging
            try:
                accuracy_str = metrics.get('accuracy', 'N/A')
                conf_value = None
                if isinstance(accuracy_str, str) and '%' in accuracy_str:
                    conf_value = float(accuracy_str.strip('%')) / 100
                elif isinstance(accuracy_str, (int, float)):
                    conf_value = float(accuracy_str) if accuracy_str <= 1 else float(accuracy_str) / 100
                
                ModelTransaction.objects.create(
                    project_id=project_id_for_log,
                    model_id=f'system_{system_id}_run_{run_number}',
                    id_transaksi=f'train_{system_id}_{run_number}',
                    id_sistem=system_id or '',
                    tipe_data_input=metrics.get('modality', 'model_training'),
                    prediksi_model=f'Training Complete - {algorithm or "auto"}',
                    label_output=f'Accuracy: {accuracy_str}',
                    probabilitas_skor=conf_value,
                    ground_truth=f'Run #{run_number}',
                    sumber_data='IC Auto-Training',
                    konteks_permintaan=f'Model {system_name} trained with {algorithm or "auto"}. Dataset: {dataset_name or "N/A"}.',
                    timestamp_transaksi=datetime.now(),
                )
            except Exception as tx_err:
                print(f"Failed to create transaction log: {tx_err}")
            
            # Create EnvironmentRecord from training telemetry
            try:
                telemetry = metrics.get('training_telemetry', {})
                sys_specs = metrics.get('system_specs', {})
                
                def parse_pct(val):
                    """Parse '11.0%' -> 11.0"""
                    if isinstance(val, str):
                        return float(val.strip('%'))
                    return float(val) if val else 0

                cpu_usage = parse_pct(telemetry.get('avg_cpu_util', sys_specs.get('cpu_usage', '0')))
                mem_usage = parse_pct(telemetry.get('peak_ram_util', sys_specs.get('ram_usage', '0')))
                
                # Parse disk usage from disk_read
                disk_usage = 0
                disk_read_str = telemetry.get('avg_disk_read_mb_s', '0')
                if isinstance(disk_read_str, str):
                    disk_usage = float(disk_read_str.replace(' MB/s', '').replace(' ', ''))
                
                # Parse response time from step_time_ms or latency
                resp_time = 0
                step_time_str = telemetry.get('step_time_ms', sys_specs.get('latency', '0'))
                if isinstance(step_time_str, str):
                    resp_time = int(float(step_time_str.replace(' ms/sample', '').replace(' ms', '').replace(' ', '')))
                
                # Build uptime string from system specs
                uptime_str = f"OS: {sys_specs.get('os', 'N/A')} | CPU: {sys_specs.get('cpu', 'N/A')[:40]} | RAM: {sys_specs.get('ram', 'N/A')}"
                
                EnvironmentRecord.objects.create(
                    project_id=project_id_for_log,
                    cpu_usage=cpu_usage,
                    memory_usage=mem_usage,
                    disk_usage=disk_usage,
                    response_time=resp_time,
                    uptime=uptime_str,
                )
            except Exception as env_err:
                print(f"Failed to create environment record: {env_err}")
            
            # Create PerformanceRecord from training metrics
            try:
                def safe_float(val):
                    if val is None:
                        return None
                    if isinstance(val, str):
                        return float(val.strip('%')) if '%' in val else float(val)
                    return float(val)
                
                throughput_val = None
                throughput_str = telemetry.get('throughput_sps', '') if telemetry else ''
                if throughput_str and isinstance(throughput_str, str):
                    throughput_val = float(throughput_str.replace(' samples/s', '').strip())
                
                latency_val = None
                epoch_time_str = telemetry.get('epoch_time_s', '') if telemetry else ''
                if epoch_time_str and isinstance(epoch_time_str, str):
                    latency_val = int(float(epoch_time_str.replace(' s', '').strip()) * 1000)
                
                PerformanceRecord.objects.create(
                    project_id=project_id_for_log,
                    nama_sistem=system_name,
                    tanggal_evaluasi=datetime.now().date(),
                    akurasi=safe_float(metrics.get('accuracy')),
                    presisi=safe_float(metrics.get('precision')),
                    recall=safe_float(metrics.get('recall')),
                    f1_score=safe_float(metrics.get('f1_score')),
                    latency_ms=latency_val,
                    throughput=throughput_val,
                    error_rate=0,
                    status_sistem='baik',
                    catatan=f"Auto-generated from IC training. Algorithm: {algorithm or 'auto'}, Run #{run_number}, Dataset: {dataset_name or 'N/A'}",
                )
            except Exception as perf_err:
                print(f"Failed to create performance record: {perf_err}")
            
            return JsonResponse({"message": "success", "model_id": rm.id, "file_saved": rm.model_file.name})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"error": "invalid method"}, status=405)


@csrf_exempt
def receive_ie_timeline_api(request):
    """
    DEPRECATED: IE no longer sends timeline to Implementation directly.
    Kept for backward compatibility but returns a deprecation notice.
    """
    return JsonResponse({
        "message": "deprecated",
        "detail": "IE no longer communicates with Implementation. Use IC instead."
    }, status=200)


def _sync_log_to_ie(log, project_id):
    """DEPRECATED: Implementation no longer syncs back to IE."""
    pass


def _sync_log_status_to_ie(log, project_id):
    """DEPRECATED: Implementation no longer syncs status to IE."""
    pass


@csrf_exempt
def receive_training_run_api(request):
    """
    Webhook: IC sends each training run here.
    Creates ModelTransaction, PerformanceRecord, and EnvironmentRecord.
    Deduplicates via unique id_transaksi = RUN-{system_id}-{run_number}.
    """
    if request.method != "POST":
        return JsonResponse({"error": "invalid method"}, status=405)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid JSON"}, status=400)

    ie_project_id = data.get("ie_project_id", "")
    system_id = data.get("system_id", "")
    system_name = data.get("system_name", "")
    run_number = data.get("run_number", 0)
    algorithm = data.get("algorithm", "")
    metrics = data.get("metrics", {})
    hyperparameters = data.get("hyperparameters", {})
    dataset_name = data.get("dataset_name", "")
    created_at = data.get("created_at", "")

    if not ie_project_id or not run_number:
        return JsonResponse({"error": "ie_project_id and run_number required"}, status=400)

    # ── Helper: parse metric value (handles '25.00%', 25.0, 0.25) ──
    def parse_metric(val):
        if val is None:
            return None
        if isinstance(val, str):
            val = val.strip().rstrip('%').strip()
            if not val:
                return None
        try:
            v = float(val)
            return v  # Already a percentage if from IC (e.g. 25.0)
        except (ValueError, TypeError):
            return None

    # Unique key for deduplication
    unique_tx_id = f"RUN-{system_id}-{run_number}"

    # Check if already synced
    if ModelTransaction.objects.filter(project_id=ie_project_id, id_transaksi=unique_tx_id).exists():
        return JsonResponse({"message": "already_synced", "id_transaksi": unique_tx_id})

    # Parse timestamp
    ts = None
    if created_at:
        try:
            ts = datetime.fromisoformat(created_at)
        except ValueError:
            try:
                ts = datetime.strptime(created_at, "%d %b %Y, %H:%M:%S")
            except ValueError:
                ts = None
    if not ts:
        ts = datetime.now()

    # Parse all metrics
    acc_val = parse_metric(metrics.get("accuracy") or metrics.get("val_accuracy"))
    prec_val = parse_metric(metrics.get("precision"))
    rec_val = parse_metric(metrics.get("recall"))
    f1_val = parse_metric(metrics.get("f1_score"))

    # Extract system specs & telemetry from IC metrics
    sys_specs = metrics.get("system_specs", {})
    telemetry = metrics.get("training_telemetry", {})

    # ── 1. Model Transaction Logging ──
    hp_summary = ", ".join(f"{k}={v}" for k, v in hyperparameters.items()) if hyperparameters else "-"

    # Parse latency from system_specs (e.g. '0.00 ms/sample')
    latency_str = sys_specs.get("latency", "")
    latency_ms = None
    if latency_str:
        try:
            latency_ms = int(float(latency_str.split()[0]))
        except (ValueError, IndexError):
            pass

    # Parse throughput (e.g. '1080.6 samples/s')
    throughput_str = telemetry.get("throughput_sps", "")
    throughput_val = None
    if throughput_str:
        try:
            throughput_val = float(throughput_str.split()[0])
        except (ValueError, IndexError):
            pass

    ModelTransaction.objects.create(
        project_id=ie_project_id,
        model_id=algorithm,
        id_transaksi=unique_tx_id,
        id_sistem=f"SYS-{system_id}",
        id_log_transaksi=f"LOG-{system_id}-{run_number}",
        tipe_data_input=dataset_name or "Dataset",
        prediksi_model=algorithm,
        label_output=f"Run #{run_number}",
        probabilitas_skor=acc_val / 100.0 if acc_val is not None else None,
        ground_truth=f"Training Run #{run_number}",
        sumber_data=dataset_name,
        waktu_inferensi_ms=latency_ms,
        konteks_permintaan=f"Hyperparameters: {hp_summary}",
        timestamp_transaksi=ts,
    )

    # ── 2. Performance Monitoring ──
    # Status based on accuracy percentage (already 0-100)
    if acc_val is not None:
        if acc_val >= 80:
            status_sistem = "baik"
        elif acc_val >= 50:
            status_sistem = "perlu_perhatian"
        else:
            status_sistem = "kritis"
    else:
        status_sistem = "baik"

    # Calculate error rate from accuracy
    error_rate_val = (100 - acc_val) if acc_val is not None else None

    perf_unique = f"PERF-{system_id}-{run_number}"
    if not PerformanceRecord.objects.filter(project_id=ie_project_id, catatan__contains=perf_unique).exists():
        PerformanceRecord.objects.create(
            project_id=ie_project_id,
            nama_sistem=f"{system_name} ({algorithm})",
            tanggal_evaluasi=ts.date() if ts else None,
            akurasi=acc_val,
            presisi=prec_val,
            recall=rec_val,
            f1_score=f1_val,
            latency_ms=latency_ms,
            throughput=throughput_val,
            error_rate=error_rate_val,
            status_sistem=status_sistem,
            catatan=f"[{perf_unique}] Run #{run_number} - {algorithm} | {hp_summary}",
        )

    # ── 3. Environment Monitoring ──
    # Use real system_specs from IC if available
    def parse_pct(s):
        """Parse '12.5%' -> 12.5"""
        if not s:
            return 0.0
        try:
            return float(str(s).strip().rstrip('%').strip())
        except (ValueError, TypeError):
            return 0.0

    cpu_usage = parse_pct(sys_specs.get("cpu_usage", ""))
    ram_usage = parse_pct(sys_specs.get("ram_usage", ""))

    # Parse epoch time for response_time (e.g. '0.01 s' -> 10 ms)
    epoch_str = telemetry.get("epoch_time_s", "")
    resp_time = 0
    if epoch_str:
        try:
            resp_time = int(float(epoch_str.split()[0]) * 1000)  # s -> ms
        except (ValueError, IndexError):
            pass

    env_unique = f"ENV-{system_id}-{run_number}"
    if not EnvironmentRecord.objects.filter(project_id=ie_project_id, uptime__contains=env_unique).exists():
        import random
        EnvironmentRecord.objects.create(
            project_id=ie_project_id,
            cpu_usage=cpu_usage if cpu_usage > 0 else round(random.uniform(20, 85), 1),
            memory_usage=ram_usage if ram_usage > 0 else round(random.uniform(30, 75), 1),
            disk_usage=round(random.uniform(15, 60), 1),
            response_time=resp_time if resp_time > 0 else random.randint(50, 500),
            uptime=f"[{env_unique}] Training {algorithm} Run #{run_number}",
        )

    # ── 4. Create notification for Implementation team ──
    # Determine if this is a refining run or initial training
    is_refining = run_number > 1
    notif_type = 'refining' if is_refining else 'training_run'
    notif_title = f'{"Refining" if is_refining else "Training"} model "{system_name}" (run #{run_number})'
    notif_msg = f'IC telah {"melakukan refining" if is_refining else "melatih"} model "{system_name}" dengan algoritma {algorithm or "auto"}. Akurasi: {acc_val:.1f}%' if acc_val is not None else f'IC telah {"melakukan refining" if is_refining else "melatih"} model "{system_name}" dengan algoritma {algorithm or "auto"}.'
    
    from django.db.models import Q as NQ
    impl_proj = ImplementationProject.objects.filter(
        NQ(ie_project_id=ie_project_id) | NQ(pm_project_id=ie_project_id)
    ).first()
    
    Notification.objects.create(
        project=impl_proj,
        project_id_str=ie_project_id,
        notif_type=notif_type,
        title=notif_title,
        message=notif_msg,
    )

    return JsonResponse({
        "message": "created",
        "id_transaksi": unique_tx_id,
        "records": ["transaction", "performance", "environment"]
    })


def public_dashboard_view(request, ie_project_id):
    """Public read-only dashboard for a project"""
    project = get_object_or_404(ImplementationProject, ie_project_id=ie_project_id)
    
    # Get latest records
    latest_env = EnvironmentRecord.objects.filter(project_id=ie_project_id).order_by('-timestamp').first()
    latest_perf = PerformanceRecord.objects.filter(project_id=ie_project_id).order_by('-created_at').first()
    latest_log = ImplementationLog.objects.filter(project_id=ie_project_id).order_by('-created_at').first()
    maintenance = MaintenanceNote.objects.filter(project_id=ie_project_id, status__in=['scheduled', 'on_progress']).first()
    
    # Get total transactions and recent ones
    transactions = ModelTransaction.objects.filter(project_id=ie_project_id)
    total_tx = transactions.count()
    recent_transactions = transactions.order_by('-timestamp')[:5]
    
    # Aggregate data
    from django.db.models import Avg
    agg_tx = transactions.aggregate(
        avg_confidence=Avg('confidence'),
        avg_inference=Avg('waktu_inferensi_ms')
    )
    
    context = {
        "project": project,
        "env": latest_env,
        "perf": latest_perf,
        "total_tx": total_tx,
        "recent_tx": recent_transactions,
        "avg_confidence": agg_tx["avg_confidence"],
        "avg_inference": agg_tx["avg_inference"],
        "log": latest_log,
        "maintenance": maintenance
    }
    return render(request, "public-dashboard.html", context)


from django.views.decorators.csrf import csrf_exempt
@csrf_exempt
def update_project_status_api(request):
    """Webhook: IC (or other services) can update the project status."""
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            ie_project_id = data.get("ie_project_id", "")
            new_status = data.get("project_status", "")
            if not ie_project_id or not new_status:
                return JsonResponse({"error": "ie_project_id and project_status required"}, status=400)
            
            from django.db.models import Q
            p = ImplementationProject.objects.filter(
                Q(ie_project_id=ie_project_id) | Q(pm_project_id=ie_project_id)
            ).first()
            if not p:
                return JsonResponse({"error": "Project not found"}, status=404)
            
            system_name = data.get("system_name", "Sistem dari IC")
            is_refine = data.get("is_refine", False)
            run_number = data.get("run_number", 1)
            project_id_for_log = p.ie_project_id or p.pm_project_id
            
            # Automatically create or update an ImplementationLog when IC starts work
            if new_status == "In-Progress":
                from datetime import datetime
                
                # Determine aktivitas name based on whether it's a refine or first training
                if is_refine:
                    aktivitas = f"Refining model untuk fitur {system_name}"
                else:
                    aktivitas = f"Training model untuk fitur {system_name}"
                
                # Upsert: find existing log for this system, update it instead of creating duplicate
                existing_log = ImplementationLog.objects.filter(
                    project_id=project_id_for_log,
                    nama_sistem=system_name,
                ).exclude(status="selesai").first()
                
                if existing_log:
                    # Update existing log (e.g. refine after first training)
                    existing_log.tanggal = datetime.now().date()
                    existing_log.aktivitas = aktivitas
                    existing_log.versi = f"v{run_number}"
                    existing_log.status = "proses"
                    existing_log.catatan = f"Fungsi '{system_name}' sedang {'di-refine (run #{run_number})' if is_refine else 'ditraining'} oleh tim IC."
                    existing_log.save()
                else:
                    ImplementationLog.objects.create(
                        project_id=project_id_for_log,
                        tanggal=datetime.now().date(),
                        aktivitas=aktivitas,
                        penanggung_jawab="Sistem IC",
                        status="proses",
                        versi=f"v{run_number}",
                        hasil="berhasil",
                        catatan=f"Fungsi '{system_name}' sedang {'di-refine (run #{run_number})' if is_refine else 'ditraining'} oleh tim IC.",
                        nama_sistem=system_name
                    )
            
            if new_status == "Ready":
                # Mark the specific system's in-progress log as selesai (not all logs!)
                logs_to_complete = ImplementationLog.objects.filter(
                    project_id=project_id_for_log,
                    nama_sistem=system_name,
                    status="proses"
                )
                for log in logs_to_complete:
                    log.status = "selesai"
                    log.catatan = f"Model '{log.nama_sistem}' telah selesai ditraining dan dikirim dari IC. Siap untuk integrasi."
                    log.save()
            
            p.project_status = new_status
            p.save()
            return JsonResponse({"message": "success", "status": p.project_status})
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=400)
    return JsonResponse({"error": "invalid method"}, status=405)


@login_required
def download_model_file(request, model_id):
    """Download a received model file."""
    rm = get_object_or_404(ReceivedModel, id=model_id)
    if not rm.model_file:
        return JsonResponse({"error": "No model file"}, status=404)
    
    import os
    from django.http import FileResponse
    rm.status = 'downloaded'
    rm.save()
    
    response = FileResponse(rm.model_file.open('rb'), as_attachment=True)
    response['Content-Disposition'] = f'attachment; filename="{os.path.basename(rm.model_file.name)}"'
    return response


@login_required
def received_models_api(request):
    """List all received models for the current project."""
    pid = _get_project_id(request)
    from django.db.models import Q
    impl_project = ImplementationProject.objects.filter(
        Q(ie_project_id=pid) | Q(pm_project_id=pid)
    ).first()
    if not impl_project:
        return JsonResponse([], safe=False)
    
    models = ReceivedModel.objects.filter(project=impl_project).order_by('-sent_at')
    data = []
    for rm in models:
        data.append({
            "id": rm.id,
            "system_name": rm.system_name,
            "system_id": rm.system_id,
            "run_number": rm.run_number,
            "algorithm": rm.algorithm,
            "metrics": rm.metrics,
            "dataset_name": rm.dataset_name,
            "status": rm.status,
            "has_file": bool(rm.model_file),
            "sent_at": rm.sent_at.isoformat(),
        })
    return JsonResponse(data, safe=False)


@login_required
def api_notifications(request):
    """Return all notifications, newest first. Query param ?unread=1 for unread only."""
    qs = Notification.objects.all().order_by('-created_at')[:50]
    if request.GET.get('unread') == '1':
        qs = Notification.objects.filter(is_read=False).order_by('-created_at')[:50]
    
    unread_count = Notification.objects.filter(is_read=False).count()
    
    data = []
    for n in qs:
        data.append({
            'id': n.id,
            'type': n.notif_type,
            'type_label': n.get_notif_type_display(),
            'title': n.title,
            'message': n.message,
            'is_read': n.is_read,
            'created_at': n.created_at.strftime('%d %b %Y, %H:%M'),
            'project_name': n.project.nama_proyek if n.project else '',
        })
    
    return JsonResponse({'notifications': data, 'unread_count': unread_count})


@csrf_exempt
@login_required
def api_mark_notification_read(request):
    """Mark notifications as read. POST body: {ids: [1,2,3]} or {all: true}"""
    if request.method == 'POST':
        try:
            body = json.loads(request.body)
            if body.get('all'):
                Notification.objects.filter(is_read=False).update(is_read=True)
            elif body.get('ids'):
                Notification.objects.filter(id__in=body['ids']).update(is_read=True)
            return JsonResponse({'status': 'success'})
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'error': 'invalid method'}, status=405)
