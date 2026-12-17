from django import forms

from .models import User, UserInfo
from .preview_login_index import reserved_login_name


class UserInfoForm(forms.ModelForm):
    class Meta:
        model = UserInfo
        fields = (
            "nickname",
            "birthday",
            "telephone",
            "avatar",
            "primary_dialect",
        )


class RegistrationForm(forms.ModelForm):
    def clean_username(self):
        username = self.cleaned_data["username"]
        if reserved_login_name(username):
            raise forms.ValidationError("用户名已被占用")
        return username


class UserForm(RegistrationForm):
    class Meta:
        model = User
        fields = ("username", "password", "email")

    def clean_email(self):
        return str(self.cleaned_data["email"]).strip().lower()


class UserFormByWechat(RegistrationForm):
    class Meta:
        model = User
        fields = ("username",)
