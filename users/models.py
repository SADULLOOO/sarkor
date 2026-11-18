import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from core.storage import private_storage

phone_validator = RegexValidator(r"^\+992\d{9}$", _("Enter a valid phone number: +992XXXXXXXXX"))


class UserManager(BaseUserManager):
    def create_user(self, phone, **extra_fields):
        if not phone:
            raise ValueError("Phone is required")
        user = self.model(phone=phone, **extra_fields)
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        user = self.model(phone=phone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser, PermissionsMixin):
    class Language(models.TextChoices):
        TG = "tg", "Тоҷикӣ"
        RU = "ru", "Русский"

    class TrustLevel(models.TextChoices):
        NEWBIE = "newbie", _("Newbie")
        PROFILE_FILLED = "profile_filled", _("Profile filled")
        VERIFIED = "verified", _("Verified")
        RELIABLE = "reliable", _("Reliable")
        CAUTION = "caution", _("Caution")

    phone = models.CharField(_("phone"), max_length=13, unique=True, validators=[phone_validator])
    name = models.CharField(_("name"), max_length=100, blank=True)
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.RU)

    is_customer = models.BooleanField(default=False)
    is_executor = models.BooleanField(default=False)
    trust_level = models.CharField(max_length=20, choices=TrustLevel.choices, default=TrustLevel.NEWBIE)
    is_blocked = models.BooleanField(default=False)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"

    def __str__(self):
        return self.name or self.phone


class ExecutorProfile(models.Model):
    MAX_CATEGORIES = 5
    MAX_PORTFOLIO_PHOTOS = 20

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="executor_profile")
    categories = models.ManyToManyField("catalog.Category", related_name="executors", blank=True)
    districts = models.ManyToManyField("catalog.District", related_name="executors", blank=True)
    photo = models.ImageField(upload_to="executors/photos/", blank=True)
    about = models.TextField(_("about"), max_length=1000, blank=True)
    experience_years = models.PositiveSmallIntegerField(null=True, blank=True)
    available_now = models.BooleanField(default=False)

    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    reviews_count = models.PositiveIntegerField(default=0)
    completed_count = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("executor profile")
        verbose_name_plural = _("executor profiles")

    def __str__(self):
        return str(self.user)


class PortfolioPhoto(models.Model):
    profile = models.ForeignKey(ExecutorProfile, on_delete=models.CASCADE, related_name="portfolio")
    image = models.ImageField(upload_to="executors/portfolio/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


def passport_upload_to(instance, filename):
    # Random name, the original one can contain the person's name.
    extension = filename.rsplit(".", 1)[-1].lower()
    return f"passports/{instance.user_id}/{uuid.uuid4().hex}.{extension}"


class Verification(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="verifications")
    passport_front = models.ImageField(upload_to=passport_upload_to, storage=private_storage)
    passport_back = models.ImageField(upload_to=passport_upload_to, storage=private_storage)
    selfie_with_passport = models.ImageField(upload_to=passport_upload_to, storage=private_storage)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    reject_reason = models.CharField(max_length=255, blank=True)
    moderator = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="verifications_decided"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = _("passport verification")
        verbose_name_plural = _("passport verifications")
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(status="pending"),
                name="one_pending_verification_per_user",
            ),
        ]

    def __str__(self):
        return f"{self.user} ({self.get_status_display()})"


@receiver(post_delete, sender=Verification)
def delete_passport_files(sender, instance, **kwargs):
    for field in ("passport_front", "passport_back", "selfie_with_passport"):
        getattr(instance, field).delete(save=False)
