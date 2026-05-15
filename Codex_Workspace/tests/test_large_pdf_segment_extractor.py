import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import Mock, patch


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "doc-extractor" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))


class LargePdfSegmentExtractorTests(unittest.TestCase):
    def test_plan_segments_uses_200_page_split_for_under_400_pages(self):
        from large_pdf_segment_extractor import plan_segments

        segments = plan_segments(227)

        self.assertEqual([(s.start_page, s.end_page) for s in segments], [(1, 200), (201, 227)])
        self.assertEqual(segments[0].name, "segment_001_p001-p200")
        self.assertEqual(segments[1].name, "segment_002_p201-p227")

    def test_plan_segments_uses_safe_chunk_size_for_over_400_pages(self):
        from large_pdf_segment_extractor import plan_segments

        segments = plan_segments(451)

        self.assertEqual([(s.start_page, s.end_page) for s in segments], [(1, 180), (181, 360), (361, 451)])
        self.assertTrue(all(segment.page_count <= 200 for segment in segments))

    def test_merge_segments_renames_images_and_rewrites_markdown_refs(self):
        from large_pdf_segment_extractor import merge_segment_outputs

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "JGJ94-2008"
            segment_1 = package / "segments" / "segment_001_p001-p200"
            segment_2 = package / "segments" / "segment_002_p201-p227"
            (segment_1 / "images").mkdir(parents=True)
            (segment_2 / "images").mkdir(parents=True)
            (segment_1 / "full.md").write_text("# 1 A\n\n![](images/image_001.png)\n", encoding="utf-8")
            (segment_2 / "full.md").write_text("# 2 B\n\n![x](images/image_001.png)\n", encoding="utf-8")
            (segment_1 / "images" / "image_001.png").write_bytes(b"one")
            (segment_2 / "images" / "image_001.png").write_bytes(b"two")

            result = merge_segment_outputs(package, [segment_1, segment_2], dry_run=False)

            merged = (package / "merged_full.md").read_text(encoding="utf-8")
            self.assertIn("![](images/seg001_image_001.png)", merged)
            self.assertIn("![x](images/seg002_image_001.png)", merged)
            self.assertEqual((package / "images" / "seg001_image_001.png").read_bytes(), b"one")
            self.assertEqual((package / "images" / "seg002_image_001.png").read_bytes(), b"two")
            self.assertIn(str(package / "segment_merge_report.md"), result["written"])

    def test_build_dry_run_plan_does_not_create_output_package(self):
        from large_pdf_segment_extractor import build_extraction_plan

        with tempfile.TemporaryDirectory() as td:
            pdf_path = Path(td) / "JGJ94-2008.pdf"
            pdf_path.write_bytes(b"%PDF placeholder")
            output_root = Path(td) / "02_Extracted_MD"

            plan = build_extraction_plan(
                pdf_path=pdf_path,
                output_root=output_root,
                category="Technical_Standards/CN_Standards/01_Foundation",
                doc_id="JGJ94-2008_建筑桩基技术规范",
                page_count=227,
                dry_run=True,
            )

            self.assertTrue(plan["dry_run"])
            self.assertEqual(plan["page_count"], 227)
            self.assertEqual(plan["segment_count"], 2)
            self.assertEqual(plan["segments"][0]["page_range"], "1-200")
            self.assertTrue(plan["will_generate"]["segments"])
            self.assertTrue(plan["will_generate"]["merged_full.md"])
            self.assertFalse(plan["package_dir_exists"])

    def test_metadata_yaml_writes_segment_fields_as_yaml_lists(self):
        from doc_formatter import generate_package_metadata_yaml

        yaml_text = generate_package_metadata_yaml(
            Doc_ID="JGJ94-2008",
            Segmented=True,
            Segment_Page_Ranges=["1-200", "201-227"],
            Merged_From=[
                "segments/segment_001_p001-p200/full.md",
                "segments/segment_002_p201-p227/full.md",
            ],
        )

        self.assertIn("Segmented: true", yaml_text)
        self.assertIn("Segment_Page_Ranges: \n  - 1-200\n  - 201-227", yaml_text)
        self.assertIn("Merged_From: \n  - segments/segment_001_p001-p200/full.md", yaml_text)

    def test_run_mineru_injects_user_mineru_token_without_logging_secret(self):
        import large_pdf_segment_extractor

        secret = "SECRET_MINERU_TOKEN"
        completed = Mock(returncode=0, stdout=f"token={secret}", stderr="")

        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            with patch.dict(large_pdf_segment_extractor.os.environ, {}, clear=True):
                with patch.object(large_pdf_segment_extractor, "_read_windows_machine_env_var", return_value=secret):
                    with patch.object(large_pdf_segment_extractor.subprocess, "run", return_value=completed) as run_mock:
                        large_pdf_segment_extractor._run_mineru(
                            "mineru_extract.py --pdf {pdf} --output {output} --model {model}",
                            output_dir / "segment.pdf",
                            output_dir,
                            "vlm",
                        )
                log_text = (output_dir / "mineru_command.log").read_text(encoding="utf-8")

        kwargs = run_mock.call_args.kwargs
        self.assertIn("env", kwargs)
        self.assertEqual(kwargs["env"]["MINERU_TOKEN"], secret)
        self.assertIn("Token detected", log_text)
        self.assertNotIn("MINERU_TOKEN_Present", log_text)
        self.assertNotIn(secret, log_text)

    def test_prepare_mineru_env_prefers_process_env_over_dotenv(self):
        import large_pdf_segment_extractor

        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            env_path.write_text("MINERU_TOKEN=DOTENV_SECRET\n", encoding="utf-8")

            with patch.dict(large_pdf_segment_extractor.os.environ, {"MINERU_TOKEN": "PROCESS_SECRET"}, clear=True):
                env = large_pdf_segment_extractor._prepare_mineru_subprocess_env(env_path=env_path)

        self.assertEqual(env["MINERU_TOKEN"], "PROCESS_SECRET")

    def test_prepare_mineru_env_uses_dotenv_when_system_env_missing(self):
        import large_pdf_segment_extractor

        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            env_path.write_text("MINERU_TOKEN=DOTENV_SECRET\n", encoding="utf-8")

            with patch.dict(large_pdf_segment_extractor.os.environ, {}, clear=True):
                with patch.object(large_pdf_segment_extractor, "_read_windows_machine_env_var", return_value=None):
                    env = large_pdf_segment_extractor._prepare_mineru_subprocess_env(env_path=env_path)

        self.assertEqual(env["MINERU_TOKEN"], "DOTENV_SECRET")

    def test_prepare_mineru_env_uses_user_env_before_dotenv(self):
        import large_pdf_segment_extractor

        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            env_path.write_text("MINERU_TOKEN=DOTENV_SECRET\n", encoding="utf-8")

            with patch.dict(large_pdf_segment_extractor.os.environ, {}, clear=True):
                with patch.object(large_pdf_segment_extractor, "_read_windows_machine_env_var", return_value=None):
                    with patch.object(large_pdf_segment_extractor, "_read_windows_user_env_var", return_value="USER_SECRET"):
                        env = large_pdf_segment_extractor._prepare_mineru_subprocess_env(env_path=env_path)

        self.assertEqual(env["MINERU_TOKEN"], "USER_SECRET")

    def test_windows_machine_env_var_returns_none_when_registry_read_fails(self):
        import large_pdf_segment_extractor

        with patch.dict(sys.modules, {"winreg": None}):
            self.assertIsNone(large_pdf_segment_extractor._read_windows_machine_env_var("MINERU_TOKEN"))

    def test_postprocess_merged_package_uses_sectioned_postprocessor_metadata(self):
        from large_pdf_segment_extractor import PageSegment, postprocess_merged_package

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "JGJ94-2008"
            package.mkdir()
            (package / "full.md").write_text(
                "# 1 General\n\n1.0.1 Body one\n\n1.0.2 Body two\n\n"
                "# Appendix A Data\n\nA.0.1 Appendix clause\n\n"
                "# Clause Explanation\n\n# 1 General\n\n1.0.1 Explanation one\n\n1.0.3 Explanation three\n",
                encoding="utf-8",
            )
            segments = [PageSegment(1, 1, 200), PageSegment(2, 201, 227)]

            result = postprocess_merged_package(
                package,
                pdf_path=Path(td) / "JGJ94.pdf",
                page_count=227,
                segments=segments,
                metadata={"Doc_ID": "JGJ94-2008", "Title": "JGJ94"},
                dry_run=True,
            )

            metadata_yaml = result["metadata_yaml"]
            chunks = result["chunks"]
            self.assertIn("Segmented: true", metadata_yaml)
            self.assertIn("Segment_Count: 2", metadata_yaml)
            self.assertIn("Segment_Page_Ranges: \n  - 1-200\n  - 201-227", metadata_yaml)
            self.assertIn("Body_Continuity: OK", metadata_yaml)
            self.assertIn("Explanation_Continuity: NOT OK", metadata_yaml)
            self.assertIn("Appendix_Continuity: OK", metadata_yaml)
            self.assertIn("Index_Status: ready_for_test_index_body_only", metadata_yaml)
            self.assertEqual(chunks["counts"]["body"], 1)
            self.assertEqual(chunks["counts"]["appendix"], 1)
            self.assertEqual(chunks["counts"]["clause_explanation"], 1)
            self.assertTrue(any("\\chunks\\body\\" in item["path"] for item in chunks["chunks"]))
            self.assertTrue(any("\\chunks\\appendix\\" in item["path"] for item in chunks["chunks"]))
            self.assertTrue(any("\\chunks\\explanation\\" in item["path"] for item in chunks["chunks"]))

    def test_postprocess_existing_package_infers_segments_without_mineru(self):
        import large_pdf_segment_extractor

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "JGJ94-2008"
            (package / "segments" / "segment_001_p001-p200").mkdir(parents=True)
            (package / "segments" / "segment_002_p201-p227").mkdir(parents=True)
            (package / "full.md").write_text(
                "# 1 General\n\n1.0.1 Body one\n\n1.0.2 Body two\n\n"
                "# Appendix A Data\n\nA.0.1 Appendix clause\n\n"
                "# Clause Explanation\n\n# 1 General\n\n1.0.1 Explanation one\n\n1.0.3 Explanation three\n",
                encoding="utf-8",
            )

            with patch.object(large_pdf_segment_extractor, "_run_mineru") as mineru_mock:
                result = large_pdf_segment_extractor.postprocess_existing_package(
                    package,
                    pdf_path=Path(td) / "JGJ94.pdf",
                    metadata={"Doc_ID": "JGJ94-2008"},
                    dry_run=True,
                )

            mineru_mock.assert_not_called()
            self.assertEqual(result["status"], "dry_run")
            self.assertEqual(result["body_chunk_count"], 1)
            self.assertEqual(result["explanation_continuity"], "NOT OK")
            self.assertIn("Segment_Count: 2", result["metadata_yaml"])
            self.assertIn("Page_Count: 227", result["metadata_yaml"])
            self.assertFalse((package / "metadata.yaml").exists())


if __name__ == "__main__":
    unittest.main()
