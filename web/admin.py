from django.contrib import admin

from .models import (
    EnvironmentRecord,
    ImplementationLog,
    LogImage,
    MaintenanceAttachment,
    MaintenanceNote,
    ModelTransaction,
    PerformanceRecord,
    UserProfile,
)


admin.site.register(ImplementationLog)
admin.site.register(LogImage)
admin.site.register(UserProfile)
admin.site.register(EnvironmentRecord)
admin.site.register(ModelTransaction)
admin.site.register(MaintenanceNote)
admin.site.register(MaintenanceAttachment)
admin.site.register(PerformanceRecord)
