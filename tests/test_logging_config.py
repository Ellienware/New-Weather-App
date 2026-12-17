import logging
import os
import tempfile
import unittest
from logging.handlers import RotatingFileHandler

import fixtures  # noqa: F401  (puts the project on sys.path)
from weather_dashboard import logging_config


class LoggingSetupTests(unittest.TestCase):
    def setUp(self):
        self.logger = logging.getLogger(logging_config.LOGGER)
        self.saved = (list(self.logger.handlers), self.logger.level, self.logger.propagate)

    def tearDown(self):
        for handler in list(self.logger.handlers):
            if getattr(handler, logging_config._MARK, False):
                self.logger.removeHandler(handler)
                handler.close()
        self.logger.handlers[:] = self.saved[0]
        self.logger.setLevel(self.saved[1])
        self.logger.propagate = self.saved[2]

    def ours(self):
        return [h for h in self.logger.handlers if getattr(h, logging_config._MARK, False)]

    def test_quiet_by_default(self):
        logger = logging_config.configure({})
        self.assertEqual(logger.level, logging.WARNING)
        self.assertFalse(logger.propagate)
        self.assertEqual(len(self.ours()), 1)

    def test_debug_flag(self):
        for value, level in (("1", logging.DEBUG), ("yes", logging.DEBUG),
                             ("0", logging.WARNING), ("false", logging.WARNING), ("", logging.WARNING)):
            with self.subTest(value=value):
                self.assertEqual(logging_config.configure({"WEATHER_DEBUG": value}).level, level)

    def test_log_file_records_info_and_rotates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "weather.log")
            logging_config.configure({"WEATHER_LOG_FILE": path})
            files = [h for h in self.ours() if isinstance(h, RotatingFileHandler)]
            self.assertEqual(len(files), 1)
            controller_log = logging.getLogger("weather_dashboard.controllers.weather_controller")
            controller_log.info("air quality unavailable")
            for handler in self.ours():
                handler.flush()
            with open(path, encoding="utf-8") as fh:
                self.assertIn("air quality unavailable", fh.read())
            for handler in self.ours():  # release the file before the folder is deleted
                handler.close()
                self.logger.removeHandler(handler)

    def test_running_it_twice_does_not_duplicate_output(self):
        logging_config.configure({})
        logging_config.configure({"WEATHER_DEBUG": "1"})
        self.assertEqual(len(self.ours()), 1)

    def test_other_handlers_are_left_alone(self):
        foreign = logging.NullHandler()
        self.logger.addHandler(foreign)
        logging_config.configure({})
        self.assertIn(foreign, self.logger.handlers)


if __name__ == "__main__":
    unittest.main()
