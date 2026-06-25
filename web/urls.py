from django.urls import path
from .views import (
    # Pages
    landing_page, login_view, pilih_project, menu_fitur,
    profile_page, project_report,
    maintenance_notes, tentang_kami, implementation_log2,
    logout_view, model_transaction_log,
    environment_monitoring, performance_monitoring,

    # Auth APIs
    register_api, login_api,

    # Project APIs
    project_list_api, select_project_api, current_project_api,
    receive_ie_project_api, receive_ic_model_api, receive_ic_features_api, sync_pm_api,
    receive_training_run_api, receive_ie_timeline_api,
    receive_pm_project_api,
    public_dashboard_view,
    update_project_status_api, download_model_file, received_models_api,
    profile_api, update_profile_name_api, update_profile_email_api,
    update_profile_password_api, update_profile_photo_api,

    # Implementation Log APIs
    log_list_api, log_detail_api, create_log_api,
    delete_log_api, update_log_api, phase_progress_api,

    # Maintenance Note APIs
    note_list_api, create_note_api, update_note_api, delete_note_api,
    api_update_ic_maintenance_note_status, api_get_ic_functions,

    # Model Transaction APIs
    transaction_list_api, create_transaction_api,
    update_transaction_api, delete_transaction_api,

    # Environment Monitoring APIs
    environment_list_api, create_environment_api,
    update_environment_api, delete_environment_api,

    # Performance Monitoring APIs
    performance_list_api, create_performance_api,
    update_performance_api, delete_performance_api,

    # Notification APIs
    api_notifications, api_mark_notification_read,
)

urlpatterns = [
    # ── Pages ─────────────────────────────────────────────────
    path('', landing_page, name='landing_page'),
    path('login/', login_view, name='login'),
    path('pilih-project/', pilih_project, name='pilih_project'),
    path('project-report/', project_report, name='project_report'),
    path('menu-fitur/', menu_fitur, name='menu_fitur'),
    path('profile/', profile_page, name='profile_page'),
    path('maintenance-notes/', maintenance_notes, name='maintenance_notes'),
    path('tentang-kami/', tentang_kami, name='tentang_kami'),
    path('implementation-log/', implementation_log2, name='implementation_log2'),
    path('model-transaction-log/', model_transaction_log, name='model_transaction_log'),
    path('environment-monitoring/', environment_monitoring, name='environment_monitoring'),
    path('performance-monitoring/', performance_monitoring, name='performance_monitoring'),
    path('logout/', logout_view, name='logout'),

    # ── API: Auth ──────────────────────────────────────────────
    path('api/auth/register/', register_api, name='register_api'),
    path('api/auth/login/', login_api, name='login_api'),

    # ── API: Projects ──────────────────────────────────────────
    path('api/projects/', project_list_api, name='project_list_api'),
    path('api/receive-ie-project/', receive_ie_project_api, name='receive_ie_project_api'),
    path('api/receive-ic-features/', receive_ic_features_api, name='receive_ic_features_api'),
    path('api/receive-pm-project/', receive_pm_project_api, name='receive_pm_project_api'),
    path('api/receive-ic-model/', receive_ic_model_api, name='receive_ic_model_api'),
    path('api/receive-training-run/', receive_training_run_api, name='receive_training_run_api'),
    path('api/receive-ie-timeline/', receive_ie_timeline_api, name='receive_ie_timeline_api'),
    path('api/projects/sync-pm/', sync_pm_api, name='sync_pm_api'),
    path('public/project/<str:ie_project_id>/dashboard/', public_dashboard_view, name='public_dashboard'),
    path('api/projects/select/', select_project_api, name='select_project_api'),
    path('api/projects/current/', current_project_api, name='current_project_api'),
    path('api/update-project-status/', update_project_status_api, name='update_project_status_api'),
    path('api/received-models/', received_models_api, name='received_models_api'),
    path('api/download-model/<int:model_id>/', download_model_file, name='download_model_file'),

    # ── API: Profile ───────────────────────────────────────────
    path('api/profile/', profile_api, name='profile_api'),
    path('api/profile/update-name/', update_profile_name_api, name='update_profile_name_api'),
    path('api/profile/update-email/', update_profile_email_api, name='update_profile_email_api'),
    path('api/profile/update-password/', update_profile_password_api, name='update_profile_password_api'),
    path('api/profile/update-photo/', update_profile_photo_api, name='update_profile_photo_api'),

    # ── API: Implementation Logs ───────────────────────────────
    path('api/logs/', log_list_api, name='log_list_api'),
    path('api/logs/<int:log_id>/', log_detail_api, name='log_detail_api'),
    path('api/logs/phase-progress/', phase_progress_api, name='phase_progress_api'),
    path('api/logs/create/', create_log_api, name='create_log_api'),
    path('api/logs/update/<int:log_id>/', update_log_api, name='update_log_api'),
    path('api/logs/delete/<int:log_id>/', delete_log_api, name='delete_log_api'),

    # ── API: Maintenance Notes ─────────────────────────────────
    path('api/notes/', note_list_api, name='note_list_api'),
    path('api/notes/create/', create_note_api, name='create_note_api'),
    path('api/notes/update/<int:note_id>/', update_note_api, name='update_note_api'),
    path('api/notes/delete/<int:note_id>/', delete_note_api, name='delete_note_api'),
    path('api/notes/ic-functions/', api_get_ic_functions, name='api_get_ic_functions'),
    path('api/update-maintenance-note-status/', api_update_ic_maintenance_note_status, name='api_update_ic_maintenance_note_status'),

    # ── API: Model Transactions ────────────────────────────────
    path('api/transactions/', transaction_list_api, name='transaction_list_api'),
    path('api/transactions/create/', create_transaction_api, name='create_transaction_api'),
    path('api/transactions/update/<int:transaction_id>/', update_transaction_api, name='update_transaction_api'),
    path('api/transactions/delete/<int:transaction_id>/', delete_transaction_api, name='delete_transaction_api'),

    # ── API: Environment Records ───────────────────────────────
    path('api/environment/', environment_list_api, name='environment_list_api'),
    path('api/environment/create/', create_environment_api, name='create_environment_api'),
    path('api/environment/update/<int:record_id>/', update_environment_api, name='update_environment_api'),
    path('api/environment/delete/<int:record_id>/', delete_environment_api, name='delete_environment_api'),

    # ── API: Performance Records ───────────────────────────────
    path('api/performance/', performance_list_api, name='performance_list_api'),
    path('api/performance/create/', create_performance_api, name='create_performance_api'),
    path('api/performance/update/<int:record_id>/', update_performance_api, name='update_performance_api'),
    path('api/performance/delete/<int:record_id>/', delete_performance_api, name='delete_performance_api'),

    # ── API: Notifications ─────────────────────────────────────
    path('api/notifications/', api_notifications, name='api_notifications'),
    path('api/notifications/mark-read/', api_mark_notification_read, name='api_mark_notification_read'),
]
