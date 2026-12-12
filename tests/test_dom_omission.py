import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from englishscript.web_targets import (
    _hybrid_allowed_hosts,
    _hybrid_payload_chapters,
    _hybrid_payload_name,
    _render_node_html,
    build_hybrid_site,
    build_static_site,
)


def node(tag, text="", children=(), attributes=None, omitted=False):
    return SimpleNamespace(
        tag=tag,
        textContent=text,
        children=list(children),
        attributes=dict(attributes or {}),
        omitted=omitted,
        className="",
        styles={},
        value="",
        checked=False,
        selected=False,
        open=False,
        hidden=False,
        disabled=False,
    )


class DomOmissionTests(unittest.TestCase):
    def test_static_renderer_skips_entire_omitted_subtree(self):
        secret = node("span", "secret wording")
        omitted = node("section", children=[secret], attributes={"data-token": "private"}, omitted=True)
        rendered = _render_node_html(node("main", children=[node("p", "public"), omitted, node("p", "still public")]), set())
        self.assertEqual(rendered, "<main><p>public</p><p>still public</p></main>")
        self.assertNotIn("secret wording", rendered)
        self.assertNotIn("private", rendered)

    def test_static_renderer_skips_marker_omission_and_preserves_non_omitted_nodes(self):
        omitted = node("div", "secret", attributes={"data-omitted": "true"})
        public = node("p", "visible")
        rendered = _render_node_html(node("main", children=[omitted, public]), set())
        self.assertEqual(rendered, "<main><p>visible</p></main>")
        self.assertNotIn("data-omitted", rendered)

    def test_static_renderer_skips_bound_omission_by_node_identity(self):
        omitted = node("div", "secret")
        rendered = _render_node_html(node("main", children=[omitted]), {id(omitted)})
        self.assertEqual(rendered, "<main></main>")

    def test_browser_renderer_removes_omitted_ancestors_and_descendants(self):
        from englishscript.web_targets import _WEB_APP_RUNTIME_JS

        self.assertIn('const holderFields = ["panel", "table", "row", "menu"]', _WEB_APP_RUNTIME_JS)
        self.assertIn("if (isOmitted(t)) continue;", _WEB_APP_RUNTIME_JS)

    def test_static_and_hybrid_builds_keep_public_subtree(self):
        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a panel called Details whose title is "Public section".\n'
            'There is a paragraph called Summary whose wording is "Public summary.".\n'
            "Set Summary's panel to Details.\n"
        )

        static = build_static_site(source, name="public.english")
        hybrid = build_hybrid_site(source, name="public.english")
        for artifact in (static, hybrid):
            page = artifact.files["index.html"].decode("utf-8")
            self.assertIn("Public section", page)
            self.assertIn("Public summary.", page)

    def test_public_builds_do_not_serialize_omitted_subtree_into_html(self):
        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a panel called Secret Box whose title is "Secret panel title".\n'
            'There is a paragraph called Secret Note whose wording is "Secret paragraph wording.".\n'
            "Set Secret Note's panel to Secret Box.\n"
            "Now Secret Box is omitted.\n"
            'There is a heading called Public Title whose wording is "Publicly visible".\n'
        )

        artifacts = (
            build_static_site(source),
            build_hybrid_site(source),
        )
        for artifact in artifacts:
            page = artifact.files["index.html"].decode("utf-8")
            self.assertNotIn("Secret panel title", page)
            self.assertNotIn("Secret paragraph wording.", page)
            self.assertIn("Publicly visible", page)
            self.assertTrue(all(b"Secret paragraph wording." not in data for data in artifact.files.values()))


    def test_client_apps_refuse_to_serialize_omitted_text(self):
        from englishscript import EnglishError
        from englishscript.web_targets import build_web_app

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a panel called Secret Box whose title is "Secret panel title".\n'
            'There is a paragraph called Secret Note whose wording is "Secret paragraph wording.".\n'
            "Set Secret Note's panel to Secret Box.\n"
            "Now Secret Box is omitted.\n"
            'There is a button called Live whose label is "Live".\n'
        )

        with self.assertRaisesRegex(EnglishError, "omitted page element"):
            build_web_app(source)
        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip") as runtime:
            with self.assertRaisesRegex(EnglishError, "omitted page element"):
                build_hybrid_site(source)
        runtime.assert_not_called()

        confidential_source = source.replace("a panel called Secret Box", "a confidential panel called Secret Box")
        static = build_static_site(confidential_source)
        self.assertTrue(all(b"Secret paragraph wording." not in data for data in static.files.values()))
        with self.assertRaisesRegex(EnglishError, "confidential panel"):
            build_web_app(confidential_source)

    def test_client_apps_reject_later_writes_to_omitted_elements(self):
        from englishscript import EnglishError
        from englishscript.web_targets import build_web_app

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            "There is a paragraph called Secret.\n"
            "Now Secret is omitted.\n"
            'There is a button called B whose label is "Continue".\n'
            "Whenever B becomes pressed:\n"
            '  Set Secret\'s wording to "PIN 4417".\n'
        )

        with self.assertRaisesRegex(EnglishError, "omitted page element"):
            build_web_app(source)
        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip") as runtime:
            with self.assertRaisesRegex(EnglishError, "omitted page element"):
                build_hybrid_site(source)
        runtime.assert_not_called()

    def test_omitted_link_target_is_not_serialized(self):
        from englishscript import EnglishError
        from englishscript.web_targets import build_web_app

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a link called Reset whose wording is "Reset" and whose target is "https://x/reset?token=abc".\n'
            "Now Reset is omitted.\n"
        )

        with self.assertRaisesRegex(EnglishError, "omitted page element"):
            build_web_app(source)
        static = build_hybrid_site(source)
        self.assertTrue(all(b"token=abc" not in data for data in static.files.values()))

    def test_confidential_panel_subkinds_remain_private_in_static_builds(self):
        from englishscript import EnglishError

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            "A vault is a kind of confidential panel.\n"
            'There is a vault called Payroll whose title is "Payroll".\n'
            'There is a paragraph called Salary whose wording is "CEO 9,000,000".\n'
            "Set Salary's panel to Payroll.\n"
        )

        with self.assertRaisesRegex(EnglishError, "confidential panel"):
            build_static_site(source)

    def test_confidential_text_copied_to_public_element_is_rejected(self):
        from englishscript import EnglishError, compile_source

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a confidential panel called Secret Box whose title is "Payroll".\n'
            'There is a paragraph called Salary whose wording is "CEO 9,000,000".\n'
            "Set Salary's panel to Secret Box.\n"
            "Now Secret Box is omitted.\n"
            "There is a paragraph called Public.\n"
            "Set Public's wording to Salary's wording.\n"
        )

        with self.assertRaisesRegex(EnglishError, "confidential wording"):
            compile_source(source)

    def test_hybrid_payload_uses_safe_names_and_relative_chapter_paths(self):
        self.assertEqual(_hybrid_payload_name(r"C:\private\directory\demo.english"), "demo.english")
        self.assertEqual(_hybrid_payload_chapters({r"book\chapter.english": "source"}), {"book/chapter.english": "source"})
        self.assertEqual(_hybrid_allowed_hosts(["API.Example.com", "api.example.com"]), ["api.example.com"])
        with self.assertRaises(ValueError):
            _hybrid_allowed_hosts(["https://api.example.com/path"])
        for unsafe in ("../chapter.english", "/outside.english", "C:/private.english", "book//chapter.english", "book/./chapter.english", "book/\0chapter.english"):
            with self.subTest(unsafe=unsafe):
                with self.assertRaises(ValueError):
                    _hybrid_payload_chapters({unsafe: "source"})
        for unsafe_name in (".", "..", "name\0.english"):
            with self.subTest(unsafe_name=unsafe_name):
                with self.assertRaises(ValueError):
                    _hybrid_payload_name(unsafe_name)

    def test_hybrid_artifact_does_not_expose_source_path_in_payload(self):
        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a heading called Title whose wording is "Ready".\n'
            'There is a button called Run whose label is "Run".\n'
            "Whenever Run becomes pressed:\n"
            '  Set Title\'s wording to "Done".\n'
        )
        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip"):
            artifact = build_hybrid_site(source, name=r"C:\private\directory\demo.english")
        payload = json.loads(artifact.files["es-app.json"])
        self.assertEqual(payload["name"], "demo.english")
        self.assertEqual(payload["allow_hosts"], [])
        self.assertNotIn("C:\\private", artifact.files["es-app.json"].decode("utf-8"))

    def test_hybrid_payload_preserves_explicit_web_host_policy(self):
        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a button called Run whose label is "Run".\n'
        )
        with patch("englishscript.web_targets.app_builder.build_runtime_zip", return_value=b"zip"):
            restricted = build_hybrid_site(source, allow_hosts=["API.Example.com"])
            open_web = build_hybrid_site(source, allow_hosts=None)
        self.assertEqual(json.loads(restricted.files["es-app.json"])["allow_hosts"], ["api.example.com"])
        self.assertIsNone(json.loads(open_web.files["es-app.json"])["allow_hosts"])

    def test_web_app_filters_initial_and_changed_link_targets(self):
        from englishscript.web_targets import build_web_app

        source = (
            "EnglishScript 1.13.\n"
            "Use the page library.\n"
            'There is a link called Go whose wording is "Go" and whose target is "javascript:alert(document.domain)".\n'
            'There is a field called Address whose wording is "https://safe.example/".\n'
            'There is a button called Update whose label is "Update address".\n'
            "Whenever Update becomes pressed:\n"
            "  Set Go's target to Address's wording.\n"
        )

        artifact = build_web_app(source)
        script = artifact.files["app.js"].decode("utf-8")
        self.assertIn("function safeLinkAddress(value)", script)
        self.assertIn('const href = safeLinkAddress(thing.fields.target);', script)
        self.assertIn('else el.removeAttribute("href");', script)
        self.assertNotIn("javascript:alert(document.domain)", script)
        self.assertNotIn('href="javascript:', artifact.files["index.html"].decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
