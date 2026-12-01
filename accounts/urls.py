from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.AppLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path(
        "password/", views.AppPasswordChangeView.as_view(), name="password-change"
    ),
    path("users/", views.UserListView.as_view(), name="user-list"),
    path("users/new/", views.UserCreateView.as_view(), name="user-create"),
    path("users/<int:pk>/edit/", views.UserUpdateView.as_view(), name="user-update"),
    path(
        "users/<int:pk>/toggle/",
        views.UserToggleActiveView.as_view(),
        name="user-toggle",
    ),
    path(
        "users/<int:pk>/password/",
        views.UserSetPasswordView.as_view(),
        name="user-password",
    ),
]
