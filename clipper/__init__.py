"""Пакет clipper.

На Windows фабрика работает без консоли (pythonw). Тогда каждый дочерний процесс без флага CREATE_NO_WINDOW
(ffmpeg, yt-dlp, streamlink, python-воркеры) открывает своё чёрное окно, и оно мигает на экране владельца.
Здесь один раз для всех модулей пакета: если вызов не задал creationflags, процесс запускается без окна.
"""
import os as _os
import subprocess as _subprocess

if _os.name == "nt" and not getattr(_subprocess.Popen, "_clipper_no_window", False):
    _CREATE_NO_WINDOW = 0x08000000
    _CONSOLE_FLAGS = 0x00000010 | 0x00000008   # CREATE_NEW_CONSOLE | DETACHED_PROCESS — их не трогаем
    _orig_init = _subprocess.Popen.__init__

    def _quiet_init(self, *args, **kwargs):
        flags = kwargs.get("creationflags", 0) or 0
        if not flags & _CONSOLE_FLAGS:
            kwargs["creationflags"] = flags | _CREATE_NO_WINDOW
        _orig_init(self, *args, **kwargs)

    _subprocess.Popen.__init__ = _quiet_init
    _subprocess.Popen._clipper_no_window = True


# IPv6 на домашнем Wi-Fi бывает «полуживым»: адрес есть, соединения висят до таймаута (WinError 10060).
# httplib2 (YouTube API) берёт первый адрес — IPv6 — и не переключается. Ставим IPv4 первым для всего пакета.
import socket as _socket

_orig_gai = _socket.getaddrinfo


def _ipv4_first(*a, **k):
    res = _orig_gai(*a, **k)
    return sorted(res, key=lambda r: r[0] != _socket.AF_INET)


_socket.getaddrinfo = _ipv4_first
