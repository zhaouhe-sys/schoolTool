import unittest
from course_sync import clock, rain_rows

class CourseMappingTests(unittest.TestCase):
    def test_leaves_and_activities_have_separate_identity(self):
        data = {"course":{"name":"模拟课","courseId":"c","classroomId":"a"},
                "activities":[{"type":14},{"type":19,"id":"9","title":"练习","createTime":0,"finished":True}],
                "leaves":[{"leafType":0},{"leafType":19,"leafId":"9","name":"练习","scoreDeadline":1794304800000,"status":"unknown"}]}
        activity, leaf = rain_rows(data,"standard")
        self.assertNotEqual(activity["source_id"],leaf["source_id"])
        self.assertIsNone(activity["due"])
        self.assertEqual(activity["status"],"review")
        self.assertEqual(leaf["due"],"2026-11-10T18:00:00+08:00")

    def test_ambiguous_date_remains_empty(self):
        self.assertIsNone(clock("11月10日前"))
        self.assertIsNone(clock("2026-11-10"))
        self.assertEqual(clock("2026-11-10 18:00"),"2026-11-10T18:00:00+08:00")
