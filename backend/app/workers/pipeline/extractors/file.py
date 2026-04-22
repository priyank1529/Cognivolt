"""
extractors/file.py — Document File Extractor (T6)
==================================================
Handles all file upload types. Uses Docling as the unified document
parser for structured formats (PDF, DOCX, PPTX) and direct file reading
for plain text. Video files are handled via ffmpeg + faster-whisper.

Supported types:
    PDF    → Docling (text-layer) → scanned detection → partial if empty
    DOCX   → Docling (heading hierarchy preserved)
    PPTX   → Docling (slide content + speaker notes)
    TXT/MD → Direct UTF-8 read with chardet encoding detection
    MP4/MOV/WEBM → ffmpeg audio extraction → faster-whisper ASR

Quality rules:
    "full"         → text successfully extracted from document
    "partial"      → Whisper ASR, or scanned PDF (no text layer)
    "metadata_only"→ file too large (> 50MB), or extraction failed

Size limit: 50MB hard limit enforced before extraction attempt.

Docling note:
    Models are downloaded and cached at Docker build time — never at
    runtime. Bake them in via: RUN python -c "from docling..."

Class hierarchy:
    BaseExtractor
    └── BaseVideoExtractor
        └── FileExtractor  (handles both document + video files)

Usage:
    extractor = FileExtractor(content_item_id, user_id)
    doc = await extractor.extract_file(
        file_path=Path("/tmp/ingestion/user_id/abc.pdf"),
        source_type="pdf",
        original_filename="research_paper.pdf",
    )
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from app.workers.pipeline.errors import ExtractionError, FileTooLargeError
from app.workers.pipeline.extractors.base import BaseVideoExtractor
from app.workers.pipeline.schemas import CanonicalDocument

logger = logging.getLogger(__name__)

# Hard file size limit in bytes (50MB)
_MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024


class FileExtractor(BaseVideoExtractor):
    """Extracts content from uploaded files.

    Acts as the single entry point for all file types. Dispatches to the
    correct sub-extractor based on source_type.

    Inherits from BaseVideoExtractor to gain:
        _transcribe_audio()   — faster-whisper ASR
        _extract_audio()      — ffmpeg audio strip
        _cleanup_temp_files() — safe temp file deletion

    Args:
        content_item_id: FK to content_items.
        user_id:         Owner's user ID.
    """

    def __init__(self, content_item_id: uuid.UUID, user_id: uuid.UUID) -> None:
        super().__init__(content_item_id, user_id)

    async def extract(self, url: str) -> CanonicalDocument:
        """Not used for file extraction — call extract_file() instead.

        Provided to satisfy BaseExtractor's abstract method requirement.
        The router calls extract_file() directly for file uploads.

        Raises:
            NotImplementedError: Always. Use extract_file() instead.
        """
        raise NotImplementedError(
            "FileExtractor.extract(url) is not supported. "
            "Use FileExtractor.extract_file(file_path, source_type, original_filename) instead."
        )

    async def extract_file(
        self,
        file_path: Path,
        source_type: str,
        original_filename: str,
        user_note: str | None = None,
    ) -> CanonicalDocument:
        """Extract content from an uploaded file.

        The primary public interface for file extraction. Validates the
        file, routes to the correct extractor, and returns a CanonicalDocument.

        Args:
            file_path:         Path to the uploaded file on disk.
            source_type:       "pdf" | "docx" | "pptx" | "txt" | "video_file"
            original_filename: Original name from the upload (used as title fallback).
            user_note:         Optional user annotation from the capture form.

        Returns:
            CanonicalDocument with extraction_quality set accurately.

        Raises:
            FileTooLargeError: If file exceeds 50MB.
            ExtractionError:   If extraction fails irrecoverably.
        """
        self.logger.info(
            "FileExtractor: processing %s (type=%s)", original_filename, source_type
        )

        # Enforce size limit before reading the file
        file_size = file_path.stat().st_size
        if file_size > _MAX_FILE_SIZE_BYTES:
            size_mb = file_size / (1024 * 1024)
            raise FileTooLargeError(
                filename=original_filename,
                size_mb=round(size_mb, 1),
            )

        # Dispatch to specific extractor
        dispatch_map = {
            "pdf": self._extract_docling,
            "docx": self._extract_docling,
            "pptx": self._extract_docling,
            "txt": self._extract_text_file,
            "video_file": self._extract_video_file,
        }

        extractor_fn = dispatch_map.get(source_type)
        if not extractor_fn:
            raise ExtractionError(
                f"Unsupported file source_type: {source_type}"
            )

        timeout = 60.0 if source_type == "pdf" else 30.0
        doc = await self._run_with_timeout(
            extractor_fn(file_path, original_filename),  # type: ignore[operator]
            timeout_seconds=timeout,
            description=f"{source_type} extraction",
        )

        if user_note and doc:
            # Inject user note into the CanonicalDocument
            return doc.model_copy(update={"user_note": user_note})  # type: ignore[return-value]
        return doc  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Docling extraction (PDF, DOCX, PPTX)
    # ------------------------------------------------------------------

    async def _extract_docling(
        self, file_path: Path, original_filename: str
    ) -> CanonicalDocument:
        """Extract document content using Docling.

        Docling provides layout-aware extraction that preserves headings,
        tables, and reading order — critical for multi-column PDFs.
        Output is exported to Markdown for consistent downstream processing.

        Args:
            file_path:         Path to the document file.
            original_filename: Used as title if no internal title found.

        Returns:
            CanonicalDocument with full or partial quality.
        """
        try:
            from docling.document_converter import DocumentConverter  # lazy import

            loop = asyncio.get_event_loop()

            def _convert_sync() -> object:
                converter = DocumentConverter()
                return converter.convert(str(file_path))

            result = await loop.run_in_executor(None, _convert_sync)
            doc = result.document  # type: ignore[attr-defined]

            # Export to markdown — preserves structure for LLM consumption
            raw_text = doc.export_to_markdown()  # type: ignore[attr-defined]

            # Detect scanned PDFs: Docling returns empty text for image-only PDFs
            suffix = file_path.suffix.lower()
            if suffix == ".pdf" and (not raw_text or len(raw_text.strip()) < 50):
                self.logger.info(
                    "FileExtractor: scanned PDF detected → partial quality: %s",
                    original_filename,
                )
                return self._build_canonical(
                    source_type="pdf",
                    extraction_quality="partial",
                    raw_text="",
                    title=self._stem(original_filename),
                    url=None,
                )

            source_type_map = {".pdf": "pdf", ".docx": "docx", ".doc": "docx", ".pptx": "pptx"}
            source_type = source_type_map.get(suffix, "pdf")

            # Use Docling's internal title or fall back to filename
            title = getattr(doc, "name", None) or self._stem(original_filename)

            return self._build_canonical(
                source_type=source_type,  # type: ignore[arg-type]
                extraction_quality="full",
                raw_text=self._sanitize_text(raw_text),
                title=title,
                url=None,
            )

        except ImportError:
            raise ExtractionError(
                "docling is not installed. Run: pip install docling"
            )
        except Exception as exc:
            raise ExtractionError(
                f"Docling extraction failed for {original_filename}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Plain text extraction (TXT, MD)
    # ------------------------------------------------------------------

    async def _extract_text_file(
        self, file_path: Path, original_filename: str
    ) -> CanonicalDocument:
        """Read a plain text or Markdown file directly.

        Uses chardet to detect the file's encoding before reading.
        Falls back to UTF-8 with error handling if detection fails.

        Args:
            file_path:         Path to the text file.
            original_filename: Used as document title.

        Returns:
            CanonicalDocument with extraction_quality "full".
        """
        try:
            import chardet  # lazy import

            raw_bytes = file_path.read_bytes()
            detected = chardet.detect(raw_bytes)
            encoding = detected.get("encoding") or "utf-8"

            try:
                raw_text = raw_bytes.decode(encoding)
            except (UnicodeDecodeError, LookupError):
                raw_text = raw_bytes.decode("utf-8", errors="replace")

            return self._build_canonical(
                source_type="txt",
                extraction_quality="full",
                raw_text=self._sanitize_text(raw_text),
                title=self._stem(original_filename),
                url=None,
            )

        except Exception as exc:
            raise ExtractionError(
                f"Text file read failed for {original_filename}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Video file extraction (MP4, MOV, WEBM)
    # ------------------------------------------------------------------

    async def _extract_video_file(
        self, file_path: Path, original_filename: str
    ) -> CanonicalDocument:
        """Transcribe a video file using ffmpeg + faster-whisper.

        Strips audio from the video, transcribes with Whisper, then
        deletes both intermediate files.

        Args:
            file_path:         Path to the video file.
            original_filename: Used as document title.

        Returns:
            CanonicalDocument with extraction_quality "partial" (ASR accuracy varies).
        """
        audio_path = file_path.parent / f"{file_path.stem}_audio.mp3"

        try:
            # Extract audio track (from BaseVideoExtractor)
            await self._extract_audio(file_path, audio_path)

            # Transcribe with Whisper
            transcript = await self._transcribe_audio(audio_path)

            return self._build_canonical(
                source_type="video_file",
                extraction_quality="partial",
                raw_text=self._sanitize_text(transcript),
                title=self._stem(original_filename),
                url=None,
            )

        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError(
                f"Video file extraction failed for {original_filename}: {exc}"
            ) from exc
        finally:
            # Always clean up the audio intermediate file
            self._cleanup_temp_files(audio_path)

    # ------------------------------------------------------------------
    # Helper
    # ------------------------------------------------------------------

    def _stem(self, filename: str) -> str:
        """Return the filename without extension, replacing underscores/hyphens.

        Args:
            filename: Original filename with extension.

        Returns:
            Human-readable title string.
        """
        return Path(filename).stem.replace("_", " ").replace("-", " ").strip()
