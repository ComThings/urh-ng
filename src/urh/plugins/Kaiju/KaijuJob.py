import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

from urh.plugins.Kaiju.KaijuClient import ACTIVE_TASK_STATES, KaijuClient, KaijuError


class KaijuJob(QObject):
    """
    Send one analyze/detailed request to Kaiju, poll its task until it ends, then read the decoded device.
    With a task id, the request is skipped and the job polls this existing task.
    The work runs in a background thread; the signals are delivered in the thread owning the job.
    """

    task_created = pyqtSignal(dict)  # task returned by analyze/detailed
    task_updated = pyqtSignal(dict)  # task read while polling
    finished = pyqtSignal(dict, dict)  # final task, device
    failed = pyqtSignal(str)  # error message

    CANCELED_MESSAGE = "Polling stopped."

    def __init__(
        self,
        client: KaijuClient,
        body: dict,
        poll_interval: float,
        timeout: float,
        task_id: str = "",
    ):
        super().__init__()
        self.client = client
        self.body = body
        self.poll_interval = poll_interval
        self.timeout = timeout
        self.task_id = task_id
        self.__cancel_event = threading.Event()
        self.__thread = None

    @property
    def is_running(self) -> bool:
        return self.__thread is not None and self.__thread.is_alive()

    def start(self):
        """
        Start the request in a background thread.

        :return: None
        """
        self.__thread = threading.Thread(target=self.__run, daemon=True)
        self.__thread.start()

    def cancel(self):
        """
        Stop polling the task. The task keeps running on the Kaiju server.

        :return: None
        """
        self.__cancel_event.set()

    def __run(self):
        """
        Body of the background thread: analyze, poll the task, read the device.

        :return: None
        """
        try:
            if self.task_id:
                task = self.client.get_task(self.task_id)
                self.task_updated.emit(task)
            else:
                task = self.client.analyze_detailed(self.body)
                self.task_id = task.get("id", "")
                if not self.task_id:
                    raise KaijuError("Kaiju returned no task id.")
                self.task_created.emit(task)

            deadline = time.monotonic() + self.timeout
            while task.get("status") in ACTIVE_TASK_STATES and not task.get("endedAt"):
                self.__wait(deadline)
                task = self.client.get_task(self.task_id)
                self.task_updated.emit(task)

            # The device can lag a little behind the end of the task
            while True:
                try:
                    device = self.client.get_device(self.task_id)
                    break
                except KaijuError as e:
                    if e.status != 404:
                        raise
                    self.__wait(deadline)

            self.finished.emit(task, device)
        except KaijuError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit("Unexpected error: {}".format(e))

    def __wait(self, deadline: float):
        """
        Sleep for one poll interval.

        :param deadline: monotonic time after which the job gives up
        :return: None
        :raise KaijuError: if the job was canceled or the deadline is reached
        """
        if time.monotonic() + self.poll_interval > deadline:
            raise KaijuError(
                "No result after {:g} s. Task {} may still finish on the Kaiju server.".format(
                    self.timeout, self.task_id
                )
            )
        if self.__cancel_event.wait(self.poll_interval):
            raise KaijuError(self.CANCELED_MESSAGE)
