import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from .models import ImplementationLog, MaintenanceNote


class ImplementationLogImageUploadTests(TestCase):
    def setUp(self):
        self.temp_media_dir = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media_dir)
        self.media_override.enable()

        self.user = User.objects.create_user(
            username="tester@example.com",
            email="tester@example.com",
            password="password123",
        )
        self.client.force_login(self.user)

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media_dir, ignore_errors=True)

    def _build_payload(self, **extra):
        payload = {
            "tanggal": "2026-04-27",
            "aktivitas": "Deploy Model",
            "penanggungJawab": "Razan Al Jibran",
            "status": "proses",
            "versi": "v1.0",
            "hasil": "berhasil",
            "catatan": "Upload gambar implementasi",
        }
        payload.update(extra)
        return payload

    def test_create_log_with_image_upload(self):
        image_file = SimpleUploadedFile(
            "bukti.png",
            b"fake-image-content",
            content_type="image/png",
        )

        response = self.client.post("/api/logs/create/", data=self._build_payload(gambar=image_file))

        self.assertEqual(response.status_code, 200)
        log = ImplementationLog.objects.get()
        self.assertTrue(log.gambar.name.startswith("implementation_logs/"))
        self.assertEqual(log.penanggung_jawab, self.user.username)
        self.assertTrue(os.path.exists(log.gambar.path))

        list_response = self.client.get("/api/logs/")
        self.assertEqual(list_response.status_code, 200)
        payload = list_response.json()
        self.assertEqual(len(payload), 1)
        self.assertTrue(payload[0]["gambar_url"].startswith("/media/implementation_logs/"))

    def test_create_log_rejects_non_image_file(self):
        document_file = SimpleUploadedFile(
            "catatan.pdf",
            b"not-an-image",
            content_type="application/pdf",
        )

        response = self.client.post("/api/logs/create/", data=self._build_payload(gambar=document_file))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "File yang diupload harus berupa gambar.")
        self.assertEqual(ImplementationLog.objects.count(), 0)

    def test_create_maintenance_note_uses_logged_in_staff_name(self):
        response = self.client.post(
            "/api/notes/create/",
            data={
                "judul": "Maintenance server",
                "deskripsi": "Restart service inferensi",
                "status": "scheduled",
                "staff": "Nama dari client harus diabaikan",
            },
        )

        self.assertEqual(response.status_code, 200)
        note = MaintenanceNote.objects.get()
        self.assertEqual(note.staff, self.user.username)
        self.assertEqual(response.json()["note"]["staff"], self.user.username)

    def test_delete_log_removes_stored_image(self):
        image_file = SimpleUploadedFile(
            "hapus.png",
            b"fake-image-content",
            content_type="image/png",
        )
        create_response = self.client.post("/api/logs/create/", data=self._build_payload(gambar=image_file))

        self.assertEqual(create_response.status_code, 200)
        log = ImplementationLog.objects.get()
        stored_path = log.gambar.path
        self.assertTrue(os.path.exists(stored_path))

        delete_response = self.client.delete(f"/api/logs/delete/{log.id}/")

        self.assertEqual(delete_response.status_code, 200)
        self.assertFalse(os.path.exists(stored_path))
        self.assertEqual(ImplementationLog.objects.count(), 0)

    def test_project_report_renders_formal_report_page(self):
        ImplementationLog.objects.create(
            project_id="TIF-2",
            tanggal="2026-05-25",
            aktivitas="Deploy model produksi",
            penanggung_jawab=self.user.username,
            status="selesai",
            hasil="berhasil",
        )
        MaintenanceNote.objects.create(
            project_id="TIF-2",
            judul="Pemeriksaan server",
            deskripsi="Pemeriksaan berkala sebelum deploy.",
            staff=self.user.username,
            status="completed",
        )

        response = self.client.get("/project-report/?project_id=TIF-2&project_name=Demo")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Laporan Project")
        self.assertContains(response, "Deploy model produksi")
        self.assertContains(response, "Pemeriksaan server")
