import json
import urllib.error
import urllib.request

# Task states that mean the Kaiju worker is still busy with the task
ACTIVE_TASK_STATES = ("scheduled", "queued", "started", "deferred")

# Task id that never exists, used to check a token without consuming quota
NULL_TASK_ID = "00000000-0000-0000-0000-000000000000"


class KaijuError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class KaijuClient(object):
    """
    Minimal client of the Kaiju REST API v1 (https://rolling.pandwarf.com/docs/swagger/v1).
    Calls are blocking, so run them outside of the GUI thread.
    """

    def __init__(self, base_url: str, token: str, timeout: float = 30):
        self.base_url = base_url.strip().rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def analyze_detailed(self, body: dict) -> dict:
        """
        Queue the analysis of a demodulated capture.

        :param body: request body with rawBitStream, rawHexStream or rawDurationStream and optional RF parameters
        :return: the created task, its "id" is used to poll the task and read the device
        """
        return self.__request("POST", "analyze/detailed", body)

    def get_task(self, task_id: str) -> dict:
        """
        Read the state of a task.

        :param task_id: UUID returned by analyze_detailed
        :return: the task, with "status", "progress", "complete" and "failedReason"
        """
        return self.__request("GET", "task/" + task_id)

    def get_device(self, task_id: str) -> dict:
        """
        Read the remote decoded by a finished analysis task.

        :param task_id: UUID returned by analyze_detailed
        :return: the device, with "remoteData" (or "tpmsData"), "rxTxConfig" and "generatedTxConfig"
        """
        return self.__request("GET", "device/" + task_id)

    def check_token(self):
        """
        Check that the server is reachable and accepts the token, without consuming analysis quota.
        Raise KaijuError if the token is refused or the server cannot be reached.

        :return: None
        """
        try:
            self.get_task(NULL_TASK_ID)
        except KaijuError as e:
            # A valid token gets a 404 for the unknown task
            if e.status != 404:
                raise

    def __request(self, method: str, path: str, body: dict = None) -> dict:
        """
        Send a request to the API and decode its JSON answer.

        :param method: HTTP method
        :param path: path relative to the base URL
        :param body: JSON body to send, if any
        :return: the decoded JSON answer
        """
        if not self.base_url:
            raise KaijuError("The Kaiju server URL is not configured.")
        if not self.token:
            raise KaijuError("The Kaiju API token is not configured.")

        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/" + path, data=data, method=method
        )
        request.add_header("Authorization", "Token " + self.token)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            raise KaijuError(self.__error_message(e), e.code) from None
        except urllib.error.URLError as e:
            raise KaijuError("Cannot reach {}: {}".format(self.base_url, e.reason))
        except (OSError, ValueError) as e:
            raise KaijuError("Request to {} failed: {}".format(self.base_url, e))

    @staticmethod
    def __error_message(error: urllib.error.HTTPError) -> str:
        """
        Build a readable message from an HTTP error answer of the API ({"message": ...}).

        :param error: the HTTP error
        :return: the message, prefixed by the HTTP status
        """
        try:
            message = json.loads(error.read().decode("utf-8")).get("message", "")
        except (OSError, ValueError, AttributeError):
            message = ""

        if isinstance(message, dict):
            # Validation errors: {"field": ["error", ...]}
            message = "; ".join(
                "{}: {}".format(field, " ".join(map(str, errors)) if isinstance(errors, list) else errors)
                for field, errors in message.items()
            )

        if not message:
            message = error.reason

        if error.code == 401:
            message += " Check the API token in the Kaiju plugin settings."

        return "HTTP {}: {}".format(error.code, message)
