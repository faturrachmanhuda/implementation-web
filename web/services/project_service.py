"""
project_service.py
------------------
Service layer untuk mengambil data project dari external API.
Memisahkan logika bisnis dari view agar clean code.
"""

import requests
import logging
from django.conf import settings

logger = logging.getLogger(__name__)

# Ganti URL ini dengan endpoint external API yang sebenarnya
EXTERNAL_API_BASE_URL = getattr(settings, 'EXTERNAL_API_BASE_URL', 'https://api.example.com')
EXTERNAL_API_TIMEOUT = getattr(settings, 'EXTERNAL_API_TIMEOUT', 10)


def fetch_all_projects():
    """
    Mengambil semua project dari external API.

    Returns:
        list: Daftar project dalam format dict.
              Setiap project memiliki: id, nama, created_at, deadline, status.

    Raises:
        ProjectServiceError: Jika terjadi error saat mengambil data.
    """
    try:
        response = requests.get(
            f"{EXTERNAL_API_BASE_URL}/projects/",
            timeout=EXTERNAL_API_TIMEOUT,
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        return response.json()

    except requests.exceptions.ConnectionError as e:
        logger.error("Koneksi ke external API gagal: %s", e)
        raise ProjectServiceError("Tidak dapat terhubung ke server project. Coba lagi nanti.")

    except requests.exceptions.Timeout:
        logger.error("Request ke external API timeout.")
        raise ProjectServiceError("Server project tidak merespons. Coba lagi nanti.")

    except requests.exceptions.HTTPError as e:
        logger.error("HTTP error dari external API: %s", e)
        raise ProjectServiceError(f"Server project mengembalikan error: {e.response.status_code}")

    except (ValueError, KeyError) as e:
        logger.error("Format response external API tidak valid: %s", e)
        raise ProjectServiceError("Format data dari server project tidak valid.")


def get_mock_projects():
    """
    Mengembalikan data project dummy untuk keperluan development/testing.
    Gunakan fungsi ini saat external API belum tersedia.
    """
    from datetime import date
    return [
        {
            "id": "proj-001",
            "nama": "Deteksi Emisi Kendaraan",
            "created_at": "2026-05-01",
            "deadline": "2026-06-01",
            "status": "active",
        },
        {
            "id": "proj-002",
            "nama": "Klasifikasi Sampah Otomatis",
            "created_at": "2026-04-15",
            "deadline": "2026-05-20",
            "status": "active",
        },
        {
            "id": "proj-003",
            "nama": "Deteksi Kantuk Pengemudi",
            "created_at": "2026-03-10",
            "deadline": "2026-04-30",
            "status": "inactive",
        },
        {
            "id": "proj-004",
            "nama": "Prediksi Curah Hujan",
            "created_at": "2026-05-03",
            "deadline": "2026-07-15",
            "status": "active",
        },
    ]


class ProjectServiceError(Exception):
    """Exception custom untuk error pada project service."""
    pass
