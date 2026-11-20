from django.contrib.auth.management import create_permissions
from django.db import migrations

GROUP_PERMISSIONS = {
    "Moderator": [
        "view_complaint",
        "change_complaint",
        "view_risksignal",
        "change_risksignal",
        "view_blacklistentry",
        "add_blacklistentry",
    ],
    "Admin": [
        "view_complaint",
        "change_complaint",
        "delete_complaint",
        "view_risksignal",
        "change_risksignal",
        "view_blacklistentry",
        "add_blacklistentry",
        "change_blacklistentry",
        "delete_blacklistentry",
    ],
}


def add_permissions(apps, schema_editor):
    for app_config in apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for name, codenames in GROUP_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=name)
        permissions = Permission.objects.filter(content_type__app_label="safety", codename__in=codenames)
        group.permissions.add(*permissions)


def remove_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    for name, codenames in GROUP_PERMISSIONS.items():
        group = Group.objects.filter(name=name).first()
        if group:
            permissions = Permission.objects.filter(content_type__app_label="safety", codename__in=codenames)
            group.permissions.remove(*permissions)


class Migration(migrations.Migration):
    dependencies = [
        ("safety", "0001_initial"),
        ("users", "0006_verification_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]
