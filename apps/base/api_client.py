import logging

import requests
from requests.exceptions import RequestException

from apps.base.exceptions import CustomException, ExternalServiceError

logger = logging.getLogger(__name__)


class ApiClient:
    """Shared HTTP client for communicating with external services.

    - Outside service down or busy (timeout, no connection, 5xx, 429):
      ExternalServiceError. It is temporary, so tasks retry it.
    - Outside service rejected our request (any other 4xx): CustomException.
      Retrying would fail again. Its own text goes only to the logger.
    - return_status=True: no error is raised for an HTTP status; the caller
      gets (result, status_code) and decides.
    Only network and HTTP errors are caught: any other error is a bug and
    must reach the global handler as one.
    """

    def __init__(self, base_url=None, headers=None, timeout=60):
        self.base_url = base_url.rstrip("/") if base_url else ""
        self.headers = headers or {}
        self.timeout = timeout
        self.session = requests.Session()

    def make_request(
        self,
        endpoint,
        method="GET",
        params=None,
        data=None,
        files=None,
        json_data=None,
        headers=None,
        return_status=False,
    ):
        """Perform an HTTP request and return the parsed response."""

        if endpoint.startswith("http"):
            url = endpoint
        elif endpoint:
            url = f"{self.base_url}/{endpoint.lstrip('/')}"
        else:
            url = self.base_url

        method = method.upper()

        combined_headers = {
            **self.headers,
            **(headers or {}),
        }

        try:
            response = self.session.request(
                method=method,
                url=url,
                params=params,
                data=data,
                files=files,
                json=json_data,
                headers=combined_headers,
                timeout=self.timeout,
            )
        except RequestException as exc:
            raise ExternalServiceError(f"{method} {url}: {exc}") from exc

        try:
            result = response.json()
        except ValueError:
            result = response.text

        if return_status:
            return result, response.status_code

        if response.status_code >= 500 or response.status_code == 429:
            raise ExternalServiceError(
                f"{method} {url}: {response.status_code} {response.text[:500]}"
            )

        if response.status_code >= 400:
            logger.warning(
                "Outside service rejected %s %s: %s %s",
                method,
                url,
                response.status_code,
                response.text[:500],
            )
            raise CustomException(
                "The outside service rejected the request.",
                code="external_service_rejected",
            )

        return result
