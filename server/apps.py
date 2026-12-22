from django.contrib.admin.apps import AdminConfig


class SarkorAdminConfig(AdminConfig):
    default_site = "django_otp.admin.OTPAdminSite"
