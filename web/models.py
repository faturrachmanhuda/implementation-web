from django.conf import settings
from django.db import models


class ImplementationLog(models.Model):
    STATUS_CHOICES = [("proses","Proses"),("selesai","Selesai"),("pending","Pending")]
    HASIL_CHOICES  = [("berhasil","Berhasil"),("gagal","Gagal")]

    project_id         = models.CharField(max_length=100, default="", blank=True, db_index=True)
    tanggal            = models.DateField(null=True, blank=True)
    aktivitas          = models.CharField(max_length=200, default="")
    penanggung_jawab   = models.CharField(max_length=200, default="")
    status             = models.CharField(max_length=50, choices=STATUS_CHOICES, default="proses")
    versi              = models.CharField(max_length=100, default="v1.0")
    hasil              = models.CharField(max_length=50, choices=HASIL_CHOICES, default="berhasil")
    catatan            = models.TextField(blank=True, default="")
    gambar             = models.FileField(upload_to="implementation_logs/", null=True, blank=True)
    lokasi_deployment  = models.CharField(max_length=200, default="")
    nama_sistem        = models.CharField(max_length=200, default="")
    created_at         = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.aktivitas} - {self.tanggal}"


class LogImage(models.Model):
    log         = models.ForeignKey(ImplementationLog, on_delete=models.CASCADE, related_name="images")
    gambar      = models.FileField(upload_to="implementation_logs/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Gambar untuk log #{self.log_id}"


class UserProfile(models.Model):
    user            = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    profile_picture = models.FileField(upload_to="profile_pics/", null=True, blank=True)

    def __str__(self):
        return f"Profil {self.user.username}"


class EnvironmentRecord(models.Model):
    project_id    = models.CharField(max_length=100, default="", blank=True, db_index=True)
    timestamp     = models.DateTimeField(auto_now_add=True)
    cpu_usage     = models.FloatField(default=0.0)
    disk_usage    = models.FloatField(default=0.0)
    memory_usage  = models.FloatField(default=0.0)
    response_time = models.IntegerField(default=0)
    uptime        = models.CharField(max_length=100, default="")

    def __str__(self):
        return f"Environment {self.timestamp:%Y-%m-%d %H:%M:%S}"


class ModelTransaction(models.Model):
    project_id           = models.CharField(max_length=100, default="", blank=True, db_index=True)
    timestamp            = models.DateTimeField(auto_now_add=True)
    model_id             = models.CharField(max_length=100, default="")
    input_features       = models.TextField(blank=True, default="")
    output_label         = models.CharField(max_length=200, default="")
    confidence           = models.FloatField(null=True, blank=True)
    data_input_model     = models.JSONField(blank=True, default=list)
    ground_truth         = models.CharField(max_length=200, blank=True, default="")
    id_log_transaksi     = models.CharField(max_length=100, default="")
    id_sistem            = models.CharField(max_length=100, default="")
    id_transaksi         = models.CharField(max_length=100, default="")
    konteks_permintaan   = models.TextField(blank=True, default="")
    label_output         = models.CharField(max_length=200, default="")
    prediksi_model       = models.CharField(max_length=200, default="")
    probabilitas_skor    = models.FloatField(null=True, blank=True)
    sumber_data          = models.CharField(max_length=200, default="")
    timestamp_transaksi  = models.DateTimeField(null=True, blank=True)
    tipe_data_input      = models.CharField(max_length=100, default="")
    waktu_inferensi_ms   = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return self.id_transaksi or f"Transaksi model #{self.pk}"


class MaintenanceNote(models.Model):
    STATUS_CHOICES = [
        ("scheduled","Scheduled"),
        ("on_progress","On Progress"),
        ("completed","Completed"),
    ]

    project_id = models.CharField(max_length=100, default="", blank=True, db_index=True)
    judul      = models.CharField(max_length=200)
    deskripsi  = models.TextField()
    staff      = models.CharField(max_length=200, default="", blank=True)
    status     = models.CharField(max_length=50, choices=STATUS_CHOICES, default="scheduled")
    fungsi     = models.JSONField(default=list, blank=True)  # ["Deteksi Buah", "Klasifikasi Hama"]
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.judul


class MaintenanceAttachment(models.Model):
    note        = models.ForeignKey(MaintenanceNote, on_delete=models.CASCADE, related_name="attachments")
    file        = models.FileField(upload_to="maintenance_notes/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Lampiran maintenance #{self.note_id}"


class PerformanceRecord(models.Model):
    STATUS_CHOICES = [
        ("baik","Baik"),
        ("perlu_perhatian","Perlu Perhatian"),
        ("kritis","Kritis"),
    ]

    project_id       = models.CharField(max_length=100, default="", blank=True, db_index=True)
    nama_sistem      = models.CharField(max_length=200)
    tanggal_evaluasi = models.DateField(null=True, blank=True)
    akurasi          = models.FloatField(null=True, blank=True)
    presisi          = models.FloatField(null=True, blank=True)
    recall           = models.FloatField(null=True, blank=True)
    f1_score         = models.FloatField(null=True, blank=True)
    latency_ms       = models.IntegerField(null=True, blank=True)
    throughput       = models.FloatField(null=True, blank=True)
    error_rate       = models.FloatField(null=True, blank=True)
    status_sistem    = models.CharField(max_length=50, choices=STATUS_CHOICES, default="baik")
    catatan          = models.TextField(blank=True, default="")
    created_at       = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.nama_sistem} - {self.tanggal_evaluasi}"


class ImplementationProject(models.Model):
    pm_project_id = models.CharField(max_length=100, db_index=True)
    ie_project_id = models.CharField(max_length=100, db_index=True)
    ic_project_id = models.CharField(max_length=100, blank=True, default='', db_index=True)
    nama_proyek = models.CharField(max_length=255)
    deskripsi = models.TextField(blank=True, default="")
    tgl_mulai = models.DateField(null=True, blank=True)
    tgl_akhir = models.DateField(null=True, blank=True)
    orchestration_timeline = models.JSONField(blank=True, default=dict)
    tim_pelaksana = models.JSONField(blank=True, default=list)
    link_blueprint = models.URLField(max_length=500, blank=True, default="")
    model_pkl = models.FileField(upload_to="received_models/", null=True, blank=True)
    project_status = models.CharField(max_length=50, default='Menunggu IC')
    source = models.CharField(max_length=20, default='self')  # 'self' or 'pm'
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.nama_proyek} ({self.ie_project_id})"


class ReceivedModel(models.Model):
    """Tracks models sent from IC to Implementation."""
    STATUS_CHOICES = [
        ('sent', 'Sent'),
        ('ready', 'Ready'),
        ('downloaded', 'Downloaded'),
    ]
    project = models.ForeignKey(ImplementationProject, on_delete=models.CASCADE, related_name='received_models')
    system_name = models.CharField(max_length=200)
    system_id = models.CharField(max_length=100)
    run_number = models.IntegerField(default=1)
    algorithm = models.CharField(max_length=200, blank=True, default='')
    metrics = models.JSONField(default=dict, blank=True)
    dataset_name = models.CharField(max_length=255, blank=True, default='')
    model_file = models.FileField(upload_to="received_models/", null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='sent')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['project', 'system_id', 'run_number']
        ordering = ['-sent_at']

    def __str__(self):
        return f"{self.system_name} Run#{self.run_number} ({self.project.nama_proyek})"


class Notification(models.Model):
    TYPE_CHOICES = [
        ('model_ready', 'Model Siap'),
        ('training_run', 'Training Run'),
        ('refining', 'Refining'),
        ('note_update', 'Maintenance Note Update'),
    ]
    project = models.ForeignKey(ImplementationProject, on_delete=models.CASCADE, related_name='notifications', null=True, blank=True)
    project_id_str = models.CharField(max_length=100, blank=True, default='', db_index=True)
    notif_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    title = models.CharField(max_length=300)
    message = models.TextField(blank=True, default='')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.notif_type}] {self.title}"
