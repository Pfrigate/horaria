from rest_framework import serializers


class InstitutionScopedSerializer(serializers.ModelSerializer):
    """Valida que toda FK apunte a objetos de la misma institución (contexto 'institution')."""

    institution = serializers.PrimaryKeyRelatedField(read_only=True)

    def get_fields(self):
        fields = super().get_fields()
        institution = self.context.get("institution")
        if institution is not None:
            for field in fields.values():
                qs = getattr(field, "queryset", None)
                if qs is not None and hasattr(qs.model, "institution_id"):
                    field.queryset = qs.filter(institution=institution)
        return fields
