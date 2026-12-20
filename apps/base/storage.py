import tempfile
from contextlib import contextmanager
from pathlib import Path

import boto3
from django.conf import settings


class FileStorage:
    """Links and downloads for the private files bucket."""

    @staticmethod
    def _client():
        return boto3.client("s3")

    @classmethod
    def upload_link(cls, key, minutes=60):
        """Return a link the browser sends the file to.

        The file goes straight to storage and never passes through Django.
        """

        return cls._client().generate_presigned_url(
            "put_object",
            Params={"Bucket": settings.FILES_BUCKET, "Key": key},
            ExpiresIn=minutes * 60,
        )

    @classmethod
    @contextmanager
    def download(cls, key):
        """Give the worker a temporary copy of the file, deleted afterwards."""

        with tempfile.NamedTemporaryFile(suffix=Path(key).suffix) as temp_file:
            cls._client().download_fileobj(settings.FILES_BUCKET, key, temp_file)
            temp_file.flush()
            yield temp_file.name
