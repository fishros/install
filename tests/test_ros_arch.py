# -*- coding: utf-8 -*-
"""在 Linux 项目根目录运行 python3 -m unittest discover -s tests -p test_ros_arch.py。"""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import base
from tools import tool_config_system_source as system
from tools import tool_install_ros as ros
from tools import tool_install_ros_auto as auto


class RosArchTest(unittest.TestCase):
    def test_dpkg_user_space(self):
        with patch.object(base, "CmdTask") as cmd:
            for arch in ("amd64", "arm64", "armhf"):
                cmd.return_value.run.return_value = (0, [arch + "\n"], [])
                self.assertEqual(base.AptUtils.getArch(), arch)
            for result in [(1, [], []), (0, [], []), (0, [" "], [])]:
                cmd.return_value.run.return_value = result
                self.assertIsNone(base.AptUtils.getArch())

    def test_unknown_arch_stops_before_writes(self):
        with patch.object(auto, "osarch", None), patch.object(auto, "run_tool_file") as run:
            self.assertFalse(auto.Tool().run())
            run.assert_not_called()
        with patch.object(system, "osarch", None), patch.object(system.Tool, "clean_old_source") as clean:
            self.assertFalse(system.Tool().change_sys_source(auto=True))
            clean.assert_not_called()

    def test_ubuntu_and_ros_sources(self):
        for arch in ("amd64", "arm64", "armhf"):
            tool = system.Tool()
            mirrors = system.ubuntu_mirrors if arch == "amd64" else system.ubuntu_ports_mirrors
            with patch.object(tool, "rank_mirrors", return_value=([mirrors[0][1]], False)) as rank:
                tool.get_source_by_system("ubuntu", "jammy", arch)
                rank.assert_called_once_with(mirrors, "jammy")
            with patch.object(ros, "FileUtils") as files:
                ros.Tool().write_ros_source(arch, "jammy", ["https://example.org/ros2"])
                self.assertIn("[arch={}]".format(arch), files.new.call_args[0][2])

    def test_foreign_package_is_skipped(self):
        with patch.object(ros, "osarch", "arm64"), patch.object(ros, "CmdTask") as cmd:
            cmd.return_value.run.side_effect = [
                (0, ["ros-humble-ros-base - base", "ros-iron-ros-base:amd64 - base"], []),
                (0, ["  Candidate: 1.0"], []),
                (0, ["  Candidate: (none)"], []),
            ]
            self.assertEqual(ros.Tool().native_ros_packages(), {"humble": "ros-humble-ros-base"})
            self.assertIn("ros-iron-ros-base:arm64", cmd.call_args[0][0])

    @patch.object(ros.RosVersions, "install_depend")
    @patch.object(ros.AptUtils, "install_pkg")
    @patch.object(ros.AdUtils, "show")
    def test_install_and_retry(self, show, install_pkg, install_depend):
        for arch in ("amd64", "arm64", "armhf"):
            for code, kind in ((1, "desktop"), (2, "ros-base")):
                with patch.object(ros, "osarch", arch), patch.object(ros, "CmdTask") as cmd:
                    cmd.return_value.run.side_effect = [
                        (0, [], []), (1, [], ["--fix-missing"]), (0, [], []), (0, [], []),
                    ]
                    ros.Tool().install_ros_packages("humble", code, {"humble": "ros-humble-ros-base"})
                    calls = [c[0][0] for c in cmd.call_args_list if " install " in c[0][0]]
                    self.assertEqual(len(calls), 3)
                    for command in calls:
                        self.assertIn("ros-humble-{}:{}".format(kind, arch), command)

    @patch.object(ros.RosVersions, "install_depend")
    @patch.object(ros.AdUtils, "show")
    def test_auto_install_noninteractive_after_sudo(self, show, install_depend):
        for code in (1, 2):
            with patch.object(ros, "CmdTask") as cmd:
                cmd.return_value.run.side_effect = [
                    None, (100, [], ["--fix-missing"]), (0, [], []),
                    (100, [], ["--fix-broken install"]), (0, [], []), (0, [], []),
                ]
                ros.Tool().install_ros_packages("foxy", code, {"foxy": "ros-foxy-ros-base"}, auto=True)
                installs = [c[0][0] for c in cmd.call_args_list if " install " in c[0][0]]
                self.assertEqual(len(installs), 5)
                for command in installs:
                    self.assertTrue(command.startswith("sudo env DEBIAN_FRONTEND=noninteractive apt "), command)

    def test_welcome_colors(self):
        output = io.StringIO()
        scenes = {"welcome": {"lines": ["小铺 https://example.org 文字", "公众号"]}}
        with patch.object(base.AdUtils, "scenes", scenes), patch.object(base.AdUtils, "shown_scenes", set()):
            with redirect_stdout(output):
                base.AdUtils.show("welcome")
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertTrue(line.startswith("\033[1;93m"))
            self.assertTrue(line.endswith("\033[0m"))
        self.assertIn("\033[4;38;5;117mhttps://example.org\033[0m\033[1;93m", lines[0])

    def test_chinese_multiple_links(self):
        text = "购买：https://a.cn/i?x=1&id=22，或 https://b.cn。关注"
        ad = {"lines": [text], "lines_en": ["English"]}
        with patch.object(base.AdUtils, "scenes", {"finish": ad}), patch.object(base.AdUtils, "shown_scenes", set()):
            with patch.object(base, "tr") as lang, redirect_stdout(io.StringIO()) as out:
                lang.lang = "en_US"
                base.AdUtils.show("finish")
            self.assertEqual(out.getvalue().count("\033[4;38;5;117m"), 2)
            self.assertIn("id=22\033[0m\033[1;93m，或", out.getvalue())
            self.assertIn("b.cn\033[0m\033[1;93m。关注", out.getvalue())

    def test_auto_preserves_board_repositories(self):
        tool = system.Tool()
        with patch.object(tool, "replace_source", side_effect=["https://mirror", None]), \
                patch.object(tool, "backup_third_party_sources", return_value=None) as move, \
                patch.object(system, "CmdTask") as cmd, patch.object(system.PrintUtils, "print_delay"):
            cmd.return_value.run.return_value = (100, [], ["connection timeout"])
            tool.apply_source(auto=True)
            move.assert_not_called()

    def test_failed_mirror_restores_sources(self):
        tool = system.Tool()
        with patch.object(tool, "clean_old_source"), patch.object(tool, "restore_sources") as restore, \
                patch.object(tool, "apply_source", return_value=(None, (100, [], []))):
            tool.change_sys_source(auto=True)
            restore.assert_called_once()

    def test_empty_tool_is_not_imported(self):
        tools = {1: {"tool": "tools/tool_demo.py", "dep": []}}
        with patch.object(base, "CmdTask") as cmd:
            cmd.return_value.run.return_value = (1, [], ["timeout"])
            self.assertIs(base.download_tools(1, tools, "https://example.org/"), False)

    def test_invalid_module_does_not_replace_valid_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tool_demo.py"
            path.write_text("class Tool: pass")
            for bad in ("", "# comment", "class Tool:"):
                with patch.object(base, "CmdTask") as cmd:
                    def fake_download():
                        Path(str(path) + ".part").write_text(bad)
                        return (0, [], [])
                    cmd.return_value.run.side_effect = fake_download
                    self.assertFalse(base.download_tool("https://example.org/demo.py", str(path)))
                    self.assertEqual(path.read_text(), "class Tool: pass")

    def test_no_debian_binary_before_changing_sources(self):
        with patch.object(ros, "osversion") as version, patch.object(ros, "osarch", "amd64"):
            version.get_name.return_value = "debian"
            for code in ("bookworm", "trixie"):
                version.get_codename.return_value = code
                self.assertFalse(ros.Tool().support_install())

    def test_download_failure_uses_path_and_error_line(self):
        tool = auto.Tool()
        tool.ros_tool = ros.Tool()
        source = "https://mirror.example/ros2/ubuntu/"
        tool.ros_tool.last_install_result = (100, ["Get:1 https://mirror.example/ubuntu ok"],
                                            ["E: Failed to fetch " + source + "pool/a.deb 404"])
        self.assertTrue(tool.mirror_failed(source))
        self.assertFalse(tool.mirror_failed("https://mirror.example/ubuntu"))
        tool.ros_tool.last_install_result = (100, [], ["E: Unmet dependencies"])
        self.assertFalse(tool.mirror_failed(source))

    def test_official_fallback_reverts_if_update_fails(self):
        tool = ros.Tool()
        old = ros.ros_mirror_dic["ustc"]["ROS2"]
        tool.ros_mirrors = [old]
        with patch.object(ros, "CmdTask") as cmd, patch.object(tool, "write_ros_source") as write:
            cmd.return_value.run.return_value = (100, [], ["timeout"])
            self.assertFalse(tool.retry_official_source(old, "humble", 1))
            self.assertEqual(write.call_count, 2)
            self.assertEqual(write.call_args_list[0][0][2], [ros.ros_mirror_dic["packages.ros"]["ROS2"]])
            self.assertEqual(write.call_args_list[1][0][2], [old])
