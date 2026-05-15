import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "skills" / "doc-extractor" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))


class MinerUPostprocessorTests(unittest.TestCase):
    def test_generate_package_metadata_yaml_uses_package_fields(self):
        from doc_formatter import generate_package_metadata_yaml

        yaml_text = generate_package_metadata_yaml(
            Doc_ID="GB50010_2010",
            Type="技术规范",
            Title="混凝土结构设计规范",
            Source="GB 50010-2010.pdf",
            Source_Path="00_Inbox/GB 50010-2010.pdf",
            Output_Path="02_Extracted_MD/Technical_Standards/GB50010_2010",
            Standard_No="GB 50010-2010",
            Page_Count=12,
            Main_MD="full.md",
            Readable_MD="readable.md",
            Chunk_Dir="chunks",
            Status="extracted",
        )

        self.assertIn("Doc_ID: GB50010_2010", yaml_text)
        self.assertIn("Source_Path: 00_Inbox/GB 50010-2010.pdf", yaml_text)
        self.assertIn("Page_Count: 12", yaml_text)
        self.assertIn("Main_MD: full.md", yaml_text)
        self.assertFalse(yaml_text.startswith("---"))

    def test_generate_yaml_header_keeps_old_fields_and_adds_readable_fields(self):
        from doc_formatter import generate_yaml_header

        yaml_text = generate_yaml_header(
            "Technical_Standards",
            "技术规范",
            "GB 50010-2010.pdf",
            {
                "division_code": "02_Structure",
                "division_zh": "主体结构",
                "sub_division": "混凝土结构",
                "confidence": "high",
            },
            country_code="CN_Standards",
            language="zh-CN",
            char_count=1200,
            Doc_ID="GB50010_2010",
            Title="混凝土结构设计规范",
            Source_Path="00_Inbox/GB 50010-2010.pdf",
            Extractor="MinerU",
            Extractor_Model="pipeline",
            PDF_Type="text",
            Index_Level="readable",
            Index_Status="pending",
            Standard_No="GB 50010-2010",
            Standard_Name="混凝土结构设计规范",
            Status="readable_generated",
        )

        self.assertTrue(yaml_text.startswith("---\n"))
        self.assertIn("Type: 技术规范", yaml_text)
        self.assertIn("Source: GB 50010-2010.pdf", yaml_text)
        self.assertIn("Doc_ID: GB50010_2010", yaml_text)
        self.assertIn("Source_Path: 00_Inbox/GB 50010-2010.pdf", yaml_text)
        self.assertIn("Index_Status: pending", yaml_text)
        self.assertIn("GB50300_Code: 02_Structure", yaml_text)

    def test_generate_readable_md_preserves_full_md_and_image_refs(self):
        from mineru_postprocessor import generate_readable_md

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "GB50010_2010"
            package.mkdir()
            full_md = package / "full.md"
            full_md.write_text("# 1 总则\n\n![图1](images/p1.png)\n\n1.0.1 条文内容\n", encoding="utf-8")

            result = generate_readable_md(
                package,
                metadata={
                    "Doc_ID": "GB50010_2010",
                    "Type": "技术规范",
                    "Title": "混凝土结构设计规范",
                    "Source": "GB 50010-2010.pdf",
                    "Standard_No": "GB 50010-2010",
                },
            )

            self.assertEqual(result["status"], "generated")
            self.assertEqual(
                full_md.read_text(encoding="utf-8"),
                "# 1 总则\n\n![图1](images/p1.png)\n\n1.0.1 条文内容\n",
            )
            readable = (package / "readable.md").read_text(encoding="utf-8")
            self.assertTrue(readable.startswith("---\n"))
            self.assertIn("Doc_ID: GB50010_2010", readable)
            self.assertIn("![图1](images/p1.png)", readable)

    def test_generate_chunks_writes_chunk_yaml_and_reports_clause_gap(self):
        from mineru_postprocessor import generate_readable_md, generate_chunks

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "GB50010_2010"
            package.mkdir()
            (package / "full.md").write_text(
                "# 1 总则\n\n1.0.1 第一条\n\n1.0.3 第三条\n\n# 2 术语\n\n2.0.1 术语条文\n",
                encoding="utf-8",
            )
            metadata = {
                "Doc_ID": "GB50010_2010",
                "Type": "技术规范",
                "Title": "混凝土结构设计规范",
                "Source": "GB 50010-2010.pdf",
                "Language": "zh-CN",
                "Standard_No": "GB 50010-2010",
                "Standard_System": "中国规范",
                "Standard_Type": "国标",
                "Division": "主体结构",
                "Sub_Division": "混凝土结构",
                "GB50300_Code": "02_Structure",
                "Discipline": "结构",
                "Extractor": "MinerU",
                "Extractor_Model": "pipeline",
            }
            generate_readable_md(package, metadata=metadata)

            result = generate_chunks(package, metadata=metadata)

            self.assertEqual(result["status"], "generated")
            self.assertEqual(len(result["chunks"]), 2)
            first_chunk = Path(result["chunks"][0]["path"]).read_text(encoding="utf-8")
            self.assertTrue(first_chunk.startswith("---\n"))
            self.assertIn("Index_Level: chunk", first_chunk)
            self.assertIn("Chapter_No: 1", first_chunk)
            self.assertIn("Start_Clause: 1.0.1", first_chunk)
            self.assertIn("End_Clause: 1.0.3", first_chunk)
            self.assertEqual(result["clause_gaps"][0]["Missing"], ["1.0.2"])

    def test_generate_chunks_separates_body_appendix_and_explanation(self):
        from mineru_postprocessor import generate_chunks

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "CECS_sample"
            package.mkdir()
            (package / "full.md").write_text(
                "# 前言\n\n说明。\n\n"
                "# 目录\n\n1 总则\n\n"
                "# 1 总则\n\n1.0.1 正文一\n\n1.0.2 正文二\n\n"
                "# 2 术语\n\n2.0.1 正文三\n\n"
                "# 附录 A 资料性附录\n\nA.0.1 附录条文\n\n"
                "# 条文说明\n\n# 1 总则\n\n1.0.1 说明一\n\n1.0.3 说明三\n\n",
                encoding="utf-8",
            )

            result = generate_chunks(package, metadata={"Doc_ID": "CECS_sample"}, dry_run=False)

            self.assertEqual(result["body_continuity"]["Status"], "OK")
            self.assertEqual(result["explanation_continuity"]["Status"], "NOT OK")
            self.assertEqual(result["index_status"], "ready_for_test_index_body_only")
            self.assertEqual(result["review_status"], "pending_explanation_review")
            self.assertTrue(result["allow_body_test_index"])
            self.assertEqual(result["counts"]["body"], 2)
            self.assertEqual(result["counts"]["appendix"], 1)
            self.assertEqual(result["counts"]["clause_explanation"], 1)

            body_chunk = Path(result["chunks"][0]["path"]).read_text(encoding="utf-8")
            explanation_chunk = Path(
                [item for item in result["chunks"] if item["Section_Type"] == "clause_explanation"][0]["path"]
            ).read_text(encoding="utf-8")
            self.assertIn("Section_Type: body", body_chunk)
            self.assertIn("Index_Weight: primary", body_chunk)
            self.assertIn("\\chunks\\body\\", result["chunks"][0]["path"])
            self.assertIn("Section_Type: clause_explanation", explanation_chunk)
            self.assertIn("Index_Weight: reference", explanation_chunk)

    def test_generate_chunks_uses_unique_section_numbered_filenames(self):
        from mineru_postprocessor import generate_chunks

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "JGJ94"
            package.mkdir()
            (package / "full.md").write_text(
                "# 1 General\n\n1.0.1 Body\n\n"
                "# Appendix A\n\nAppendix text\n\n"
                "# Appendix B\n\nMore appendix text\n",
                encoding="utf-8",
            )

            result = generate_chunks(package, metadata={"Doc_ID": "JGJ94"}, dry_run=False)

            appendix_chunks = [item for item in result["chunks"] if item["Section_Type"] == "appendix"]
            appendix_files = sorted((package / "chunks" / "appendix").glob("*.md"))
            self.assertEqual(len(appendix_chunks), 2)
            self.assertEqual(len(appendix_files), 2)
            self.assertEqual(len({item["path"] for item in appendix_chunks}), 2)
            self.assertEqual(appendix_files[0].name, "001_Appendix_A.md")
            self.assertEqual(appendix_files[1].name, "002_Appendix_B.md")

    def test_generate_chunks_does_not_treat_toc_appendix_entries_as_appendix_chunks(self):
        from mineru_postprocessor import generate_chunks

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "JGJ94"
            package.mkdir()
            (package / "full.md").write_text(
                "# 目录\n\n"
                "7 混凝土预制桩与钢桩施工…… 56\n\n"
                "附录A 桩型与成桩工艺选择…… 66\n\n"
                "附录B 预应力混凝土空心桩基本参数…… 68\n\n"
                "条文说明 160\n\n"
                "# 1 总则\n\n1.0.1 Body\n\n"
                "# 附录 A 桩型与成桩工艺选择\n\nA.0.1 Appendix A\n\n"
                "# 附录 B 预应力混凝土空心桩基本参数\n\nB.0.1 Appendix B\n\n",
                encoding="utf-8",
            )

            result = generate_chunks(package, metadata={"Doc_ID": "JGJ94"}, dry_run=True)

            self.assertEqual(result["counts"]["appendix"], 2)
            self.assertEqual(
                [Path(item["path"]).name for item in result["chunks"] if item["Section_Type"] == "appendix"],
                ["001_附录_A_桩型与成桩工艺选择.md", "002_附录_B_预应力混凝土空心桩基本参数.md"],
            )

    def test_postprocess_mineru_package_dry_run_does_not_write(self):
        from mineru_postprocessor import postprocess_mineru_package

        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "GB50010_2010"
            package.mkdir()
            (package / "full.md").write_text("# 1 总则\n\n1.0.1 条文内容\n", encoding="utf-8")

            result = postprocess_mineru_package(
                package,
                metadata={"Doc_ID": "GB50010_2010", "Title": "混凝土结构设计规范"},
                dry_run=True,
            )

            self.assertTrue(result["dry_run"])
            self.assertTrue(result["would_write"])
            self.assertFalse((package / "metadata.yaml").exists())
            self.assertFalse((package / "readable.md").exists())
            self.assertFalse((package / "chunks").exists())


if __name__ == "__main__":
    unittest.main()
