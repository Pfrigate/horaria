import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("El email es obligatorio.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, is_superadmin=True)
        return self._create_user(email, password, **extra)


class User(AbstractUser):
    """Usuario identificado por email. `first_name`=nombre, `last_name`=apellidos,
    `last_login`=último acceso, `is_active`=activo."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = None
    email = models.EmailField("email", unique=True)
    phone = models.CharField("teléfono", max_length=30, blank=True)
    is_superadmin = models.BooleanField(
        "superadministrador de plataforma",
        default=False,
        help_text="Acceso global a todas las instituciones (rol SUPERADMIN).",
    )
    created_at = models.DateTimeField("fecha de creación", auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    class Meta:
        ordering = ["email"]
        verbose_name = "usuario"

    def save(self, *args, **kwargs):
        self.email = (self.email or "").lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email
