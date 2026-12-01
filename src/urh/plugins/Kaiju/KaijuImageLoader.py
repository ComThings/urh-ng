import hashlib
import os
import threading
import urllib.error
import urllib.parse
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

from urh.plugins.Kaiju.KaijuClient import KaijuError

# Keys that may hold the URL of a picture of the identified remote, checked in this order
# in remoteData, tpmsData and the device itself. Kaiju sends remoteData.imageUrl, an absolute URL of a
# static file, or "" when it has no picture for the remote.
IMAGE_URL_KEYS = ("imageUrl",)

MAX_IMAGE_SIZE = 5 * 1024 * 1024

# File extension of the disk cache for each accepted content type
IMAGE_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}


def find_image_url(device: dict) -> str:
    """
    Find the URL of the picture of the remote in a device read from Kaiju.

    :param device: device read from Kaiju
    :return: the URL as returned by Kaiju, may be relative, "" if there is none
    """
    if not isinstance(device, dict):
        return ""
    for data in (device.get("remoteData"), device.get("tpmsData"), device):
        if not isinstance(data, dict):
            continue
        for key in IMAGE_URL_KEYS:
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def resolve_url(url: str, base_url: str) -> str:
    """
    Resolve a URL returned by Kaiju against the API base URL.

    :param url: absolute or relative URL
    :param base_url: base URL of the Kaiju API, e.g. https://rolling.pandwarf.com/api/v1
    :return: the absolute URL
    """
    return urllib.parse.urljoin(base_url.strip().rstrip("/") + "/", url.strip())


def same_host(url: str, other_url: str) -> bool:
    """
    Tell whether two URLs point to the same scheme, host and port.

    :param url: first URL
    :param other_url: second URL
    :return: True if the origins are equal
    """
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(other_url)
    return (a.scheme.lower(), a.hostname, a.port) == (b.scheme.lower(), b.hostname, b.port)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """
    Refuse redirections, so the token sent to the Kaiju host is never forwarded to another host.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_image(url: str, base_url: str, token: str, timeout: float) -> tuple:
    """
    Download a picture. Blocking, so run it outside of the GUI thread.
    The API token is sent only when the picture is on the host of the Kaiju API.

    :param url: absolute or relative URL of the picture
    :param base_url: base URL of the Kaiju API
    :param token: API token
    :param timeout: timeout of the request, in seconds
    :return: (image bytes, content type)
    :rtype: tuple[bytes, str]
    :raise KaijuError: if the URL is refused or the download fails
    """
    absolute_url = resolve_url(url, base_url)
    if urllib.parse.urlsplit(absolute_url).scheme.lower() not in ("http", "https"):
        raise KaijuError("Unsupported image URL: {}".format(absolute_url))

    request = urllib.request.Request(absolute_url, method="GET")
    request.add_header("Accept", "image/*")
    with_token = bool(token.strip()) and same_host(absolute_url, base_url)
    if with_token:
        request.add_header("Authorization", "Token " + token.strip())
    opener = urllib.request.build_opener(_NoRedirect) if with_token else urllib.request.build_opener()

    try:
        with opener.open(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type().lower()
            if not content_type.startswith("image/"):
                raise KaijuError("Not an image: {} ({})".format(absolute_url, content_type))
            length = response.headers.get("Content-Length")
            if length is not None and length.isdigit() and int(length) > MAX_IMAGE_SIZE:
                raise KaijuError("Image too large: {} bytes".format(length))
            data = response.read(MAX_IMAGE_SIZE + 1)
            if len(data) > MAX_IMAGE_SIZE:
                raise KaijuError("Image too large: more than {} bytes".format(MAX_IMAGE_SIZE))
            return data, content_type
    except urllib.error.HTTPError as e:
        raise KaijuError("HTTP {} for {}".format(e.code, absolute_url), e.code) from None
    except urllib.error.URLError as e:
        raise KaijuError("Cannot download {}: {}".format(absolute_url, e.reason))
    except (OSError, ValueError) as e:
        raise KaijuError("Download of {} failed: {}".format(absolute_url, e))


class KaijuImageCache(QObject):
    """
    Download the pictures of the remotes in background threads and cache them in memory and on disk.
    The signals are delivered in the thread owning the cache.
    """

    loaded = pyqtSignal(str, bytes)  # url as given to request(), image bytes
    failed = pyqtSignal(str, str)  # url as given to request(), error message

    def __init__(self, cache_dir: str, settings_provider, parent=None):
        """
        :param cache_dir: folder of the disk cache, created when needed
        :param settings_provider: returns the current (base_url, token, timeout) of the plugin
        :param parent: parent object
        """
        super().__init__(parent)
        self.cache_dir = cache_dir
        self.settings_provider = settings_provider
        self.memory = {}  # type: dict[str, bytes]
        self.__pending = set()
        self.__lock = threading.Lock()

    def cache_file(self, absolute_url: str, content_type: str = "") -> str:
        """
        Return the disk cache file of a picture: sha256(url) + extension.

        :param absolute_url: absolute URL of the picture
        :param content_type: content type of the picture, "" to search an existing file
        :return: the path, "" if no file is cached and no content type is given
        """
        name = hashlib.sha256(absolute_url.encode("utf-8")).hexdigest()
        if content_type:
            return os.path.join(self.cache_dir, name + IMAGE_EXTENSIONS.get(content_type, ".img"))
        if os.path.isdir(self.cache_dir):
            for filename in os.listdir(self.cache_dir):
                if os.path.splitext(filename)[0] == name:
                    return os.path.join(self.cache_dir, filename)
        return ""

    def cached(self, url: str):
        """
        Return a picture from the memory or the disk cache, without downloading it.

        :param url: absolute or relative URL of the picture
        :return: the image bytes, None if not cached
        :rtype: bytes | None
        """
        base_url, _, _ = self.settings_provider()
        absolute_url = resolve_url(url, base_url)
        if absolute_url in self.memory:
            return self.memory[absolute_url]

        filename = self.cache_file(absolute_url)
        if filename:
            try:
                with open(filename, "rb") as f:
                    data = f.read(MAX_IMAGE_SIZE + 1)
                if 0 < len(data) <= MAX_IMAGE_SIZE:
                    self.memory[absolute_url] = data
                    return data
            except OSError:
                pass
        return None

    def request(self, url: str) -> bool:
        """
        Emit loaded with the picture, from the cache or after a download in a background thread.

        :param url: absolute or relative URL of the picture
        :return: True if the picture came from the cache and loaded was already emitted
        """
        data = self.cached(url)
        if data is not None:
            self.loaded.emit(url, data)
            return True

        with self.__lock:
            if url in self.__pending:
                return False
            self.__pending.add(url)
        threading.Thread(target=self.__download, args=(url,) + tuple(self.settings_provider()), daemon=True).start()
        return False

    def __download(self, url: str, base_url: str, token: str, timeout: float):
        """
        Body of the background thread: download a picture and store it in the caches.

        :param url: URL as given to request()
        :param base_url: base URL of the Kaiju API
        :param token: API token
        :param timeout: timeout of the request, in seconds
        :return: None
        """
        try:
            data, content_type = download_image(url, base_url, token, timeout)
            absolute_url = resolve_url(url, base_url)
            self.memory[absolute_url] = data
            try:
                os.makedirs(self.cache_dir, exist_ok=True)
                with open(self.cache_file(absolute_url, content_type), "wb") as f:
                    f.write(data)
            except OSError:
                pass  # the memory cache still works
            self.loaded.emit(url, data)
        except KaijuError as e:
            self.failed.emit(url, str(e))
        except Exception as e:
            self.failed.emit(url, "Unexpected error: {}".format(e))
        finally:
            with self.__lock:
                self.__pending.discard(url)

    def clear(self) -> int:
        """
        Empty the memory and the disk cache.

        :return: number of deleted files
        """
        self.memory.clear()
        removed = 0
        if os.path.isdir(self.cache_dir):
            for filename in os.listdir(self.cache_dir):
                try:
                    os.remove(os.path.join(self.cache_dir, filename))
                    removed += 1
                except OSError:
                    pass
        return removed
