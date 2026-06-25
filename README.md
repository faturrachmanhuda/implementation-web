<p align="center">
  <img src="https://img.shields.io/badge/Django-092E20?style=for-the-badge&logo=django&logoColor=white" />
  <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black" />
  <img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" />
  <img src="https://img.shields.io/badge/REST_API-FF6F00?style=for-the-badge&logo=fastapi&logoColor=white" />
</p>

# Implementation - Web

> **Subsistem Deployment, Monitoring, dan Pemeliharaan Model AI**
>
> Bagian dari ekosistem **Intelligence System** - Platform Terintegrasi untuk Siklus Hidup Pengembangan Kecerdasan Buatan.

## Tentang Proyek

**Intelligence Engineerings** adalah platform terintegrasi yang dirancang untuk mendukung seluruh siklus hidup (*lifecycle*) pengembangan proyek berbasis kecerdasan buatan (AI). Platform ini dikembangkan sebagai bagian dari mata kuliah **Sistem Cerdas Blok** di **Universitas Trisakti**, dengan tujuan memberikan pengalaman langsung kepada mahasiswa dalam membangun sistem perangkat lunak berskala besar yang saling terintegrasi.

Platform ini terdiri dari **5 subsistem** yang masing-masing menangani fase berbeda dalam *lifecycle* pengembangan AI:

| No | Subsistem | Deskripsi |
|----|-----------|-----------|
| 1 | **Intelligence Engineering** | Perencanaan & perancangan blueprint proyek AI |
| 2 | **Project Management** | Manajemen proyek, tugas, dan timeline |
| 3 | **Intelligence Creation** | Pembuatan & pelatihan model machine learning |
| 4 | **Dataset Management** | Pengelolaan dataset dan distribusi data |
| 5 | **Implementation** | Deployment, monitoring, dan pemeliharaan model AI |

Aplikasi web ini merupakan sistem utama untuk subsistem **Implementation**, yang bertanggung jawab atas seluruh fase pasca-training: pencatatan deployment, monitoring performa model di production, pengelolaan transaksi model, dan pemeliharaan sistem AI.

## Fitur Utama

### Project & Model Management

- **Project Selection** - Pilih proyek yang diterima dari IE/PM/IC untuk dikelola implementasinya
- **Project Report** - Laporan lengkap per proyek: timeline orchestration, tim pelaksana, dan link blueprint
- **Received Models** - Daftar model .pkl yang diterima dari Intelligence Creation, siap diunduh
- **Model Download** - Unduh file model machine learning untuk deployment ke environment production
- **Public Dashboard** - Dashboard publik per proyek yang dapat diakses tanpa login

### Implementation Log

- **Activity Logging** - Catat setiap aktivitas deployment: tanggal, penanggung jawab, versi, lokasi deployment
- **Status Tracking** - Lacak status setiap aktivitas (Proses, Selesai, Pending) dan hasil (Berhasil, Gagal)
- **Phase Progress** - Visualisasi progress per fase implementasi
- **Image Attachments** - Lampirkan screenshot atau bukti visual pada setiap log

### Model Transaction Log

- **Transaction Recording** - Catat setiap transaksi inferensi model: input features, output prediksi, confidence score
- **Inference Metrics** - Rekam waktu inferensi (ms), sumber data, dan konteks permintaan
- **Ground Truth Tracking** - Bandingkan prediksi model dengan label sebenarnya

### Maintenance Notes

- **Maintenance Scheduling** - Buat jadwal maintenance dengan status: Scheduled, On Progress, Completed
- **IC Function Linking** - Hubungkan catatan maintenance dengan fungsi spesifik di Intelligence Creation
- **Bi-directional Sync** - Sinkronisasi status maintenance notes dengan Intelligence Creation secara real-time
- **File Attachments** - Lampirkan dokumen pendukung pada setiap catatan maintenance

### Environment Monitoring

- **Resource Tracking** - Monitor CPU usage, disk usage, memory usage, dan response time
- **Uptime Recording** - Catat uptime sistem untuk setiap environment
- **Historical Data** - Lihat riwayat penggunaan resource dari waktu ke waktu

### Performance Monitoring

- **ML Metrics Dashboard** - Monitor metrik model: Accuracy, Precision, Recall, F1-Score
- **System Health** - Status sistem: Baik, Perlu Perhatian, Kritis
- **Latency & Throughput** - Pantau latency (ms), throughput, dan error rate
- **Evaluation History** - Riwayat evaluasi performa model per tanggal

### Notification System

- **Real-time Notifications** - Notifikasi untuk model baru, training run, dan update maintenance
- **Notification Types** - Kategori: Model Siap, Training Run, Refining, Maintenance Note Update

## Tech Stack

| Teknologi | Versi | Keterangan |
|-----------|-------|------------|
| Python | 3.12 | Bahasa pemrograman utama |
| Django | 6.0 | Web framework |
| Django REST Framework | 3.17 | API layer |
| SimpleJWT | 5.5 | JWT authentication |
| JavaScript | ES6+ | Frontend interactivity |
| Chart.js | CDN | Data visualization |
| TailwindCSS | CDN | Styling framework |
| SQLite | 3 | Database |
| Docker | Latest | Containerization |
| Nginx | Alpine | Reverse proxy |
| Gunicorn | 21.2 | WSGI HTTP server |

## Getting Started

### Prerequisites

- [Python](https://www.python.org/downloads/) (>= 3.10)
- [Docker](https://docs.docker.com/get-docker/) (untuk deployment via container)
- Git

### Installation (Local Development)

```bash
# Clone repository
git clone https://github.com/faturrachmanhuda/implementation-web.git

# Masuk ke direktori proyek
cd implementation-web

# Buat virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# Install dependencies
pip install -r requirements.txt

# Jalankan migrasi database
python manage.py migrate

# Jalankan development server
python manage.py runserver
```

### Deployment (Docker)

```bash
# Dari root project (folder yang berisi docker-compose.yml)
docker compose up -d --build impl_web

# Akses di browser
# http://localhost/tif2/implementation/
```

### Konfigurasi

Pengaturan utama terdapat di `implementation_web/settings.py`. Untuk deployment, pastikan variabel environment berikut sudah dikonfigurasi:

```
DEBUG=0
DJANGO_SETTINGS_MODULE=implementation_web.settings
FORCE_SCRIPT_NAME=/tif2/implementation
```

## Struktur Proyek

```
main_web/
|-- manage.py
|-- requirements.txt
|-- Dockerfile
|-- entrypoint.sh
|-- implementation_web/         # Konfigurasi Django
|   |-- settings.py
|   |-- urls.py
|   +-- wsgi.py
|-- web/                        # Aplikasi utama
|   |-- models.py               # ImplementationLog, ModelTransaction, MaintenanceNote,
|   |                           # EnvironmentRecord, PerformanceRecord, ImplementationProject,
|   |                           # ReceivedModel, Notification
|   |-- views.py                # View functions & API endpoints
|   |-- urls.py                 # URL routing
|   |-- templates/              # HTML templates
|   |   |-- landing-page.html   # Landing page
|   |   |-- login.html          # Halaman login
|   |   |-- pilih-project.html  # Pilih proyek
|   |   |-- menu-fitur.html     # Menu fitur utama
|   |   |-- project-report.html # Laporan proyek
|   |   |-- implementation-log2.html    # Log implementasi
|   |   |-- model-transaction-log.html  # Log transaksi model
|   |   |-- maintenance-notes.html      # Catatan pemeliharaan
|   |   |-- environment-monitoring.html # Monitoring environment
|   |   |-- performance-monitoring.html # Monitoring performa
|   |   |-- profile-page.html          # Profil pengguna
|   |   |-- public-dashboard.html       # Dashboard publik
|   |   +-- tentang-kami.html           # Tentang kami
+   +-- static/                 # Static assets (CSS, JS, images)
```

## API Endpoints

### Autentikasi

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| POST | `/api/auth/register/` | Registrasi akun baru |
| POST | `/api/auth/login/` | Login dan dapatkan token |

### Proyek

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| GET | `/api/projects/` | Daftar semua proyek |
| POST | `/api/projects/select/` | Pilih proyek aktif |
| GET | `/api/projects/current/` | Proyek yang sedang aktif |
| GET | `/api/received-models/` | Daftar model yang diterima dari IC |
| GET | `/api/download-model/<id>/` | Download file model |

### Implementation Logs

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| GET | `/api/logs/` | Daftar log implementasi |
| POST | `/api/logs/create/` | Buat log baru |
| PUT | `/api/logs/update/<id>/` | Update log |
| DELETE | `/api/logs/delete/<id>/` | Hapus log |
| GET | `/api/logs/phase-progress/` | Progress per fase |

### Maintenance Notes

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| GET | `/api/notes/` | Daftar catatan maintenance |
| POST | `/api/notes/create/` | Buat catatan baru |
| PUT | `/api/notes/update/<id>/` | Update catatan |
| DELETE | `/api/notes/delete/<id>/` | Hapus catatan |

### Monitoring

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| GET/POST | `/api/transactions/` | List & create transaksi model |
| GET/POST | `/api/environment/` | List & create data environment |
| GET/POST | `/api/performance/` | List & create data performa |

### Integrasi

| Method | Endpoint | Deskripsi |
|--------|----------|-----------|
| POST | `/api/receive-ie-project/` | Terima proyek dari IE |
| POST | `/api/receive-pm-project/` | Terima proyek dari PM |
| POST | `/api/receive-ic-model/` | Terima model dari IC |
| POST | `/api/receive-ic-features/` | Terima fitur dari IC |
| POST | `/api/receive-training-run/` | Terima info training run dari IC |
| POST | `/api/receive-ie-timeline/` | Terima timeline orchestration dari IE |

## Integrasi Antar-Subsistem

Implementation merupakan subsistem terakhir dalam pipeline dan menerima data dari semua subsistem lain:

| Arah | Subsistem | Mekanisme |
|------|-----------|-----------|
| IE -> IMPL | Intelligence Engineering | Terima proyek, blueprint link, dan timeline orchestration |
| PM -> IMPL | Project Management | Terima project assignment |
| IC -> IMPL | Intelligence Creation | Terima model .pkl, fitur, dan info training run |
| IMPL -> IC | Intelligence Creation | Kirim maintenance notes untuk perbaikan model |

## Dokumentasi

| Dokumen | Link |
|---------|------|
| User Guide | [Download PDF](https://drive.google.com/file/d/1WTeHLY9JuE3rY4PTO3hp7VTAXNJax0UE/view?usp=sharing) |
| UML Diagrams (APPL) | [Download PDF](https://drive.google.com/file/d/1feMkxV2QAGJ4yXbWxB_K1bZZDuGjGf61/view?usp=sharing) |
| Live Demo | [Open Web App](http://38.47.94.194/tif2/implementation/) |

## Subsistem Terkait

| Subsistem | Web | Mobile |
|-----------|-----|--------|
| Intelligence Engineering | [GitHub](https://github.com/faturrachmanhuda/intelligence-engineering-web) | [GitHub](https://github.com/faturrachmanhuda/intelligence-engineering-mobile) |
| Project Management | [GitHub](https://github.com/faturrachmanhuda/project-management-web) | [GitHub](https://github.com/faturrachmanhuda/project-management-mobile) |
| Intelligence Creation | [GitHub](https://github.com/faturrachmanhuda/intelligence-creation-web) | [GitHub](https://github.com/faturrachmanhuda/intelligence-creation-mobile) |
| Dataset Management | [GitHub](https://github.com/faturrachmanhuda/dataset-management-web) | [GitHub](https://github.com/faturrachmanhuda/dataset-management-mobile) |
| Implementation | *You are here* | [GitHub](https://github.com/faturrachmanhuda/implementation-mobile) |

## Tim Pengembang

Dikembangkan oleh mahasiswa **Universitas Trisakti**, Fakultas Teknologi Industri, Program Studi Teknik Informatika.

## Lisensi

Proyek ini dikembangkan untuk keperluan akademis dalam rangka mata kuliah **Sistem Cerdas Blok**.

<p align="center">
  <b>Intelligence Engineerings</b> - Integrated AI Development Lifecycle Platform<br/>
  <sub>Universitas Trisakti | 2024/2025</sub>
</p>
