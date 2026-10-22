import tempfile
import unittest
from pathlib import Path

from ttreport.replay import (
    Template,
    TemplateError,
    load_template,
    save_template,
    strip_headers,
)

URL = (
    "https://www.tiktok.com/api/report/?aid=1988&app_language=en"
    "&report_type=user&object_id=olduser&nickname=olduser&reason=90013&device_id=12345"
)


def make_template(body=None) -> Template:
    return Template(
        method="POST",
        url=URL,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.tiktok.com/@olduser",
            "Cookie": "sessionid=abc; msToken=xyz",
            "Host": "www.tiktok.com",
            "Content-Length": "42",
            "Accept-Encoding": "gzip, deflate",
        },
        body=body,
        captured_at="1761000000",
        source_target="olduser",
    )


class MutateTests(unittest.TestCase):
    def test_query_target_and_reason_rewritten(self):
        url, headers, body, changed = make_template().mutate("newuser", 9007, user_id="7123")
        self.assertIn("object_id=7123", url)
        self.assertIn("nickname=newuser", url)
        self.assertIn("reason=9007", url)
        self.assertIn("aid=1988", url)
        self.assertIn("device_id=12345", url)
        self.assertIsNone(body)
        self.assertEqual(headers["Cookie"], "sessionid=abc; msToken=xyz")
        self.assertCountEqual(changed, ["url:object_id", "url:nickname", "url:reason"])

    def test_object_id_falls_back_to_username_without_uid(self):
        url, _, _, _ = make_template().mutate("newuser", 9007)
        self.assertIn("object_id=newuser", url)

    def test_form_body_mutated(self):
        template = make_template(body="object_id=olduser&reason=90013&extra=keep")
        url, _, body, changed = template.mutate("newuser", 9020)
        self.assertIn("object_id=newuser", body)
        self.assertIn("reason=9020", body)
        self.assertIn("extra=keep", body)
        self.assertIn("object_id=newuser", url)
        self.assertCountEqual(
            changed,
            ["url:object_id", "url:nickname", "url:reason", "body:object_id", "body:reason"],
        )

    def test_json_body_mutated(self):
        template = make_template(body='{"object_id":"olduser","reason":90013,"note":"x"}')
        _, _, body, changed = template.mutate("newuser", 9007, user_id="555")
        payload = __import__("json").loads(body)
        self.assertEqual(payload["object_id"], "555")
        self.assertEqual(payload["reason"], 9007)
        self.assertEqual(payload["note"], "x")
        self.assertCountEqual(
            changed,
            ["url:object_id", "url:nickname", "url:reason", "body:object_id", "body:reason"],
        )

    def test_template_without_target_rejected(self):
        template = Template(
            method="POST",
            url="https://www.tiktok.com/api/report/?aid=1988&reason=90013",
            headers={},
            body=None,
            captured_at="0",
            source_target="x",
        )
        with self.assertRaises(TemplateError):
            template.mutate("newuser", 9007)

    def test_sec_uid_body_replaced_when_known(self):
        template = make_template(body='{"sec_uid":"OLDSEC","object_id":"olduser"}')
        _, _, body, _ = template.mutate("newuser", 9007, sec_uid="NEWSEC")
        self.assertIn("NEWSEC", body)

    FEEDBACK_URL = (
        "https://www.tiktok.com/aweme/v2/aweme/feedback/?aid=1988"
        "&object_id=7183609921706640390&nickname=Dee%20moniq"
        "&owner_id=7183609921706640390&target=7183609921706640390"
        "&uniqueId=deemoniq&secUid=&reason=90012&report_type=user"
        "&msToken=keepme&X-Bogus=1&X-Dynosaur=a%2Fb~c/d"
    )

    def make_feedback_template(self) -> Template:
        return Template(
            method="GET",
            url=self.FEEDBACK_URL,
            headers={"Cookie": "sessionid=abc", "User-Agent": "Mozilla/5.0"},
            body=None,
            captured_at="1761000000",
            source_target="deemoniq",
        )

    def test_feedback_query_all_target_fields_rewritten(self):
        template = self.make_feedback_template()
        url, _, body, changed = template.mutate("newuser", 9007, user_id="42")
        self.assertIn("object_id=42", url)
        self.assertIn("owner_id=42", url)
        self.assertIn("target=42", url)
        self.assertIn("uniqueId=newuser", url)
        self.assertIn("nickname=newuser", url)
        self.assertIn("reason=9007", url)
        self.assertIn("msToken=keepme", url)
        self.assertIn("X-Bogus=1", url)
        self.assertIsNone(body)
        self.assertCountEqual(
            changed,
            ["url:object_id", "url:nickname", "url:owner_id", "url:target",
             "url:uniqueId", "url:reason"],
        )

    def test_feedback_sec_uid_stays_empty_when_unresolved(self):
        url, _, _, _ = self.make_feedback_template().mutate("newuser", 9007)
        self.assertIn("secUid=&", url)
        self.assertNotIn("secUid=newuser", url)

    def test_feedback_sec_uid_replaced_when_known(self):
        url, _, _, changed = self.make_feedback_template().mutate(
            "newuser", 9007, sec_uid="NEWSEC"
        )
        self.assertIn("secUid=NEWSEC", url)
        self.assertIn("url:secUid", changed)

    def test_signature_params_kept_byte_identical(self):
        # a parse/encode round trip would turn a%2Fb into a%252Fb and / into
        # %2F, invalidating the signature; mutate must touch only target+reason
        url, _, _, _ = self.make_feedback_template().mutate(
            "newuser", 9007, user_id="42"
        )
        self.assertIn("X-Dynosaur=a%2Fb~c/d", url)
        self.assertIn("msToken=keepme", url)
        self.assertIn("X-Bogus=1", url)
        self.assertIn("aid=1988", url)
        self.assertIn("report_type=user", url)


class PersistenceTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "template.json"
            save_template(make_template(body="a=b"), path)
            loaded = load_template(path)
            self.assertEqual(loaded, make_template(body="a=b"))

    def test_missing_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_template(Path(tmp) / "absent.json"))

    def test_corrupt_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "template.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(TemplateError):
                load_template(path)


class HeaderTests(unittest.TestCase):
    def test_hop_by_hop_stripped_session_kept(self):
        stripped = strip_headers(make_template().headers)
        self.assertNotIn("Host", stripped)
        self.assertNotIn("Content-Length", stripped)
        self.assertNotIn("Accept-Encoding", stripped)
        self.assertIn("Cookie", stripped)
        self.assertIn("User-Agent", stripped)


class FromNetworkTests(unittest.TestCase):
    def test_builds_template(self):
        template = Template.from_network(
            url="https://www.tiktok.com/api/report/?object_id=a&reason=90013",
            method="post",
            headers={"Cookie": "x"},
            post_data="object_id=a",
            source_target="a",
        )
        self.assertEqual(template.method, "POST")
        self.assertEqual(template.source_target, "a")
        self.assertEqual(template.body, "object_id=a")


if __name__ == "__main__":
    unittest.main()
