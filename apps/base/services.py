from django.db.models import Q


class BaseService:
    """Logic shared by the services. A service that lists rows extends it."""

    # Set by each service: the model fields its list can be filtered and searched by.
    # A new filter or search field is one more field name in these tuples.
    FILTER_FIELDS = ()
    SEARCH_FIELDS = ()

    @classmethod
    def apply_filters(cls, queryset, filters=None):
        """Return the queryset narrowed by the search text and the exact filters.

        filters is a dict keyed by the model's field names, plus "search":
        {"search": "ana", "role": "admin", "is_active": True}.
        search looks in SEARCH_FIELDS in any letter case. Empty values are skipped.
        """

        filters = filters or {}

        search = filters.get("search")
        if search:
            matches_any_field = Q()
            for field in cls.SEARCH_FIELDS:
                matches_any_field |= Q(**{f"{field}__icontains": search})
            queryset = queryset.filter(matches_any_field)

        # Only FILTER_FIELDS are read, so a caller can never filter on another column.
        exact_matches = {
            field: filters[field]
            for field in cls.FILTER_FIELDS
            if filters.get(field) not in (None, "")
        }
        return queryset.filter(**exact_matches)

    @staticmethod
    def save_changes(instance, **sent):
        """Save the sent fields that changed. A field left as None is not touched.

        Returns the names of the fields that changed, so the caller can react.
        Nothing changed means no query at all.
        """

        changes = {
            field: value
            for field, value in sent.items()
            if value is not None and getattr(instance, field) != value
        }
        if changes:
            for field, value in changes.items():
                setattr(instance, field, value)
            instance.save(update_fields=[*changes, "modified_at"])

        return list(changes)
