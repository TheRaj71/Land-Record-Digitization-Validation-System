from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

from config.models import BaseModel


class UserManager(BaseUserManager):
    """Manager for Clerk-backed users without local passwords."""

    def create_user(self, clerk_user_id: str, email: str, **extra_fields):
        if not clerk_user_id:
            raise ValueError("clerk_user_id is required")
        if not email:
            raise ValueError("email is required")

        email = self.normalize_email(email)
        user = self.model(clerk_user_id=clerk_user_id, email=email, **extra_fields)
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, clerk_user_id: str, email: str, **extra_fields):
        extra_fields.setdefault("role", User.Role.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(clerk_user_id=clerk_user_id, email=email, **extra_fields)


class User(BaseModel, AbstractBaseUser, PermissionsMixin):
    """Custom user model authenticated via Clerk JWTs."""

    class Role(models.TextChoices):
        USER = "USER", "User"
        ADMIN = "ADMIN", "Admin"

    clerk_user_id = models.CharField(max_length=255, unique=True)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=32, null=True, blank=True)
    role = models.CharField(max_length=32, default=Role.USER)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["clerk_user_id"]

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.email} ({self.role})"
