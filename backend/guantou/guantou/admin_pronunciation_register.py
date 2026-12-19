from django import forms
from django.core import signing


class ReadingRegisterForm(forms.Form):
    snapshot = forms.CharField(widget=forms.HiddenInput)
    evidence_id = forms.TypedChoiceField(label="标注依据", coerce=int, required=False)

    def __init__(self, *args, variant, state, **kwargs):
        super().__init__(*args, **kwargs)
        self.writing = state["writing"]
        self.signature_value = {
            "variant_id": variant.pk,
            "reading": state["reading"],
            "current": state["current"],
            "writing": self.writing,
        }
        self.initial["snapshot"] = signing.dumps(
            self.signature_value, salt="admin-pronunciation-register"
        )
        current = state["current"] or {}
        self.fields["evidence_id"].choices = [("", "由管理员核定")] + state["choices"]
        self.initial["evidence_id"] = current.get("evidence_id")
        labels = [unit["stratum"] for unit in current.get("units", ())]
        self.strata_fields = {}
        if state["editable"] and not state["book"]:
            for index, character in enumerate(self.writing):
                name = f"stratum_{index}"
                self.strata_fields[name] = character
                self.fields[name] = forms.ChoiceField(
                    label=f"第 {index + 1} 字 · {character}",
                    choices=[
                        ("", "待核"),
                        ("literary", "文读"),
                        ("colloquial", "白读"),
                    ],
                    required=False,
                    initial=labels[index] if labels else "",
                )

    def clean_snapshot(self):
        try:
            submitted = signing.loads(
                self.cleaned_data["snapshot"], salt="admin-pronunciation-register"
            )
        except signing.BadSignature as error:
            raise forms.ValidationError("页面已失效，请刷新后重新核对") from error
        if submitted != self.signature_value:
            raise forms.ValidationError("读音或主写法已更新，请刷新后重新核对")
        return submitted

    def clean(self):
        data = super().clean()
        if self.data.get("intent") == "withdraw":
            data["register_annotation"] = None
            return data
        units = [
            {"character": character, "stratum": data.get(name) or None}
            for name, character in self.strata_fields.items()
        ]
        if not any(unit["stratum"] for unit in units):
            self.add_error(None, "请至少标注一字有确证的文读或白读")
        data["register_annotation"] = {
            "evidence_id": data.get("evidence_id"),
            "writing": self.writing,
            "units": units,
        }
        return data
