"""Offline setting and sender checks with a stubbed Douyin session."""
import datetime
import queue
import unittest
from unittest.mock import patch

import main


JOB = ('1', '抖音', '小明', '08:30', '[续火花]', '自动发送')


class SettingsTests(unittest.TestCase):
    def test_rotation(self):
        today = datetime.date.today()
        choices = {main.resolve(JOB, ('[续火花]', '早呀|早安', '每日轮换'),
                                today + datetime.timedelta(i))[0][4] for i in range(3)}
        self.assertEqual(choices, {'[续火花]', '早呀', '早安'})

    def test_fallback_only_when_sticker_is_missing(self):
        for error, expected in ((main.MissingSticker, ['[续火花]', '早呀']),
                                (RuntimeError, ['[续火花]'])):
            with self.subTest(error=error), patch.object(main, 'Embedded') as fake:
                fake.return_value.run.side_effect = [error('模拟'), None]
                requests, results = queue.Queue(), queue.Queue()
                requests.put(('send', JOB, '早呀'))
                requests.put(('exit', None, ''))
                main.worker(requests, results, None, host=object())
                calls = [entry.args[1] for entry in fake.return_value.run.call_args_list]
                self.assertEqual(calls, expected)
                self.assertEqual(results.get_nowait()[2], len(expected) == 1)
                self.assertTrue(results.empty())


if __name__ == '__main__':
    unittest.main()
