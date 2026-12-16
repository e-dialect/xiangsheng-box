"""Optional, independently revocable location consent. No public coordinates."""

import json
import math
import os

from Crypto.Cipher import AES
from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from siteconfig.models import RegionalGrant
from siteconfig.stations import scoped
from .models import AdministrativePlace, LocationAccess, Recording, RecordingLocation


class PlaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdministrativePlace
        fields = ("id", "code", "name", "full_name", "level")


def private_key():
    try:
        key = bytes.fromhex(settings.RECORDING_LOCATION_KEY)
        if len(key) == 32:
            return key
    except (ValueError, TypeError):
        pass
    raise serializers.ValidationError("本站未启用精确定位存储，请移除定位后提交。")


class ObservationInput(serializers.Serializer):
    consent = serializers.BooleanField()
    crs = serializers.ChoiceField(choices=["WGS84"])
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    accuracy_m = serializers.FloatField(min_value=0, required=False)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or data.get("consent") is not True:
            raise serializers.ValidationError("请主动确认本次录音的精确定位授权。")
        for field in ("latitude", "longitude", "accuracy_m"):
            if field in data and (
                type(data[field]) not in (float, int)
                or abs(data[field]) > 1e9
                or not math.isfinite(data[field])
            ):
                raise serializers.ValidationError("定位数据无效。")
        private_key()
        return super().to_internal_value(data)


def cipher_for(observation, nonce):
    cipher = AES.new(private_key(), AES.MODE_GCM, nonce=nonce)
    cipher.update(
        f"recording-location:v1:{observation.recording_id}:{observation.owner_id}".encode()
    )
    return cipher


def store_observation(recording, data):
    if not data:
        return
    observation = RecordingLocation(recording=recording, owner_id=recording.recorder_id)
    nonce = os.urandom(12)
    raw = json.dumps(
        {k: v for k, v in data.items() if k != "consent"}, allow_nan=False
    ).encode()
    ciphertext, tag = cipher_for(observation, nonce).encrypt_and_digest(raw)
    observation.ciphertext = nonce + tag + ciphertext
    observation.save(force_insert=True)


def location_scopes(user):
    # This sensitive role is opt-in even for a site or district manager.
    if not user.is_authenticated or not user.is_active or not user.is_staff:
        return set()
    grants = RegionalGrant.objects.filter(
        user=user, role=RegionalGrant.Role.LOCATION, valid_until__gt=timezone.now()
    ).select_related("dialect")
    return {node for grant in grants for node in grant.dialect.descendant_ids()}


def read_observation(observation, user):
    rec = observation.recording
    if (
        rec.status == Recording.Status.WITHDRAWN
        or rec.recorder_id != observation.owner_id
        or not user.is_active
        or (
            user.pk != observation.owner_id
            and rec.usage_dialect_id not in location_scopes(user)
        )
    ):
        raise Http404
    blob = bytes(observation.ciphertext)
    try:
        raw = cipher_for(observation, blob[:12]).decrypt_and_verify(
            blob[28:], blob[12:28]
        )
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise Http404 from None
    LocationAccess.objects.create(recording=rec, actor=user, event="view")
    return payload


def erase_observation(recording, user):
    if recording.recorder_id != user.pk:
        raise PermissionDenied("仅录制者可以撤销精确定位授权。")
    removed, _ = RecordingLocation.objects.filter(
        recording=recording, owner=user
    ).delete()
    if removed:
        LocationAccess.objects.create(recording=recording, actor=user, event="erase")


@transaction.atomic
def private_location_response(request, pk):
    rec = get_object_or_404(scoped(Recording.objects.select_for_update()), pk=pk)
    if request.method == "DELETE":
        erase_observation(rec, request.user)
        return Response(status=204)
    observation = get_object_or_404(RecordingLocation, recording=rec)
    return Response(read_observation(observation, request.user))
