from django.urls import path
from django.views.decorators.csrf import csrf_exempt

from .. import phone_identity, verification, views
from ..view import wechat, xhs
from ..view.follow import FollowManage, FollowRecommendations
from ..view.forget import Forget
from ..view.manage import Manage, ManageEmail, ManagePassword

app_name = "users"

urlpatterns = [
    path("app", views.app),
    path("phone", phone_identity.phone_login),
    path("xhs/phone", phone_identity.phone_login, {"xhs": True}),
    path("email-code", verification.email_code),
    path("phone-code", verification.phone_code),
    path("forget", csrf_exempt(Forget.as_view())),
    path("recommendations", csrf_exempt(FollowRecommendations.as_view())),
    path("<int:id>", csrf_exempt(Manage.as_view())),
    path("<int:id>/follow", csrf_exempt(FollowManage.as_view())),
    path("<int:id>/password", csrf_exempt(ManagePassword.as_view())),
    path("<int:id>/password/reset", csrf_exempt(wechat.WechatManage.as_view())),
    path("<int:id>/email", csrf_exempt(ManageEmail.as_view())),
    path("wechat", csrf_exempt(wechat.WechatLogin.as_view())),
    path("wechat/register", csrf_exempt(wechat.WechatRegister.as_view())),
    path("<int:id>/wechat", csrf_exempt(wechat.BindWechat.as_view())),
    path("wechat/web", csrf_exempt(wechat.WechatWebLogin.as_view())),
    path("wechat/web/register", csrf_exempt(wechat.WechatWebRegister.as_view())),
    path("<int:id>/wechat/web", csrf_exempt(wechat.BindWechatWeb.as_view())),
    path("xhs", csrf_exempt(xhs.XhsLogin.as_view())),
    path("xhs/register", csrf_exempt(xhs.XhsRegister.as_view())),
    path("<int:id>/xhs", csrf_exempt(xhs.BindXhs.as_view())),
]
