from django.contrib.auth.management import create_permissions
from django.db import migrations

GROUPS = ["Moderator", "Admin"]
PERMISSIONS = [("tasks", "view_task"), ("deliveries", "view_delivery"), ("vacancies", "view_vacancy")]


def _find_permissions(apps):
    Permission = apps.get_model("auth", "Permission")
    found = []
    for app_label, codename in PERMISSIONS:
        found.extend(Permission.objects.filter(content_type__app_label=app_label, codename=codename))
    return found


def add_permissions(apps, schema_editor):
    for app_label, _codename in PERMISSIONS:
        app_config = apps.get_app_config(app_label)
        app_config.models_module = True
        create_permissions(app_config, apps=apps, verbosity=0)
        app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    for name in GROUPS:
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.add(*_find_permissions(apps))


def remove_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for group in Group.objects.filter(name__in=GROUPS):
        group.permissions.remove(*_find_permissions(apps))


class Migration(migrations.Migration):
    dependencies = [
        ("safety", "0003_text_check"),
        ("deliveries", "0002_live_map"),
        ("tasks", "0004_text_check"),
        ("vacancies", "0003_text_check"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]
