from django.db import migrations

# slug, name_tg, name_ru
TEMPLATES = [
    ("seller", "Фурӯшанда", "Продавец"),
    ("loader", "Боркаш", "Грузчик"),
    ("cook", "Ошпаз", "Повар"),
    ("driver", "Ронанда", "Водитель"),
    ("waiter", "Пешхизмат", "Официант"),
    ("cleaner", "Фаррош", "Уборщик"),
    ("cashier", "Хазинадор", "Кассир"),
    ("security", "Посбон", "Охранник"),
    ("courier", "Курйер", "Курьер"),
]


def add_templates(apps, schema_editor):
    VacancyTemplate = apps.get_model("vacancies", "VacancyTemplate")
    position = 0
    for slug, name_tg, name_ru in TEMPLATES:
        VacancyTemplate.objects.update_or_create(
            slug=slug, defaults={"name_tg": name_tg, "name_ru": name_ru, "position": position}
        )
        position += 1


def remove_templates(apps, schema_editor):
    VacancyTemplate = apps.get_model("vacancies", "VacancyTemplate")
    slugs = []
    for slug, _name_tg, _name_ru in TEMPLATES:
        slugs.append(slug)
    VacancyTemplate.objects.filter(slug__in=slugs).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("vacancies", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_templates, remove_templates),
    ]
