from django.urls import include, path

from ..view import hinghwa_login, wechat_bridge

bridge_patterns = [
    path("availability", wechat_bridge.availability),
    path("start", wechat_bridge.start),
    path("details", wechat_bridge.details),
    path("confirm", wechat_bridge.confirm),
    path("confirm-bound", wechat_bridge.confirm, {"action": "bound"}),
    path("confirm-register", wechat_bridge.confirm, {"action": "register"}),
    path("bind-confirm", wechat_bridge.confirm, {"action": "bind"}),
    path("exchange", wechat_bridge.exchange),
    path("cancel", wechat_bridge.cancel),
]

urlpatterns = [
    path("hinghwa/availability", hinghwa_login.availability),
    path("hinghwa", hinghwa_login.login),
    path("wechat/bridge/", include(bridge_patterns)),
]
