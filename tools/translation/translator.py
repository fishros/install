# -*- coding: utf-8 -*-
import subprocess
import threading
import xml.etree.ElementTree as ET

import tools.base


class Linguist:
    """保留旧工具的 tr 接口。地区仅用于镜像选择，界面始终使用中文。"""

    lang = "zh_CN"
    country = "CN"

    def __init__(self):
        tools.base.tr = self
        threading.Thread(target=self.detect_region, daemon=True).start()

    @staticmethod
    def tr(string):
        return string

    def isCN(self):
        return self.country == "CN"

    def detect_region(self):
        try:
            data = subprocess.check_output(
                ["wget", "-qO-", "-T", "4", "-t", "1", "--header=Accept: application/xml",
                 "https://ip.renfei.net/"], timeout=5)
            country = ET.fromstring(data).findtext("location/countryCode")
            if country:
                self.country = country
        except (OSError, subprocess.SubprocessError, ET.ParseError):
            # 无法定位时沿用默认的国内镜像测速流程。
            return
