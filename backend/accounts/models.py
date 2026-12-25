"""
Custom User model and manager for Krikbuzz Live.
"""

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.db import models


class UserManager(BaseUserManager):
    """Manager for email-based authentication and role-aware user creation."""

    def create_user(self, email, name, password=None, **extra_fields):
        if not email:
            raise ValueError('An email address is required.')
        if not name or not str(name).strip():
            raise ValueError('A name is required.')

        normalized_email = self.normalize_email(email).strip().lower()
        clean_name = str(name).strip()

        extra_fields.setdefault('role', self.model.Role.FAN)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)

        user = self.model(
            email=normalized_email,
            name=clean_name,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, name, password=None, **extra_fields):
        extra_fields.setdefault('role', self.model.Role.ADMIN)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')
        if extra_fields.get('role') != self.model.Role.ADMIN:
            raise ValueError('Superuser must have role=admin.')

        return self.create_user(email=email, name=name, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user model using unique email for authentication."""

    class Role(models.TextChoices):
        FAN = 'fan', 'Fan'
        ADMIN = 'admin', 'Admin'

    email = models.EmailField(unique=True, max_length=255)
    name = models.CharField(max_length=150)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.FAN,
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    class Meta:
        ordering = ('-date_joined',)

    def __str__(self):
        return f'{self.email} ({self.role})'

    @property
    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN
