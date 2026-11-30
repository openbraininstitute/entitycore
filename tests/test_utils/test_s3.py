import base64
import datetime as dt
import hashlib
import io
import math
import uuid
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import boto3
import botocore.client
import botocore.exceptions
import pytest

from app.config import settings, storages
from app.db.types import EntityType, StorageType
from app.utils import s3 as test_module

from tests.utils import PROJECT_ID, VIRTUAL_LAB_ID

pytestmark = pytest.mark.usefixtures("_create_buckets")

STORAGE_ENDPOINT_URL = "http://s3-for-the-service:9000"
PRESIGNED_URL_ENDPOINT_URL = "http://s3-for-the-users:9000"


def _upload(s3, bucket, key, data=b"content"):
    s3.upload_fileobj(io.BytesIO(data), Bucket=bucket, Key=key)


def _exists(s3, bucket, key):
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except botocore.exceptions.ClientError:
        return False
    return True


def _read(s3, bucket, key):
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read()


def _sigv4_client(endpoint_url=None):
    return boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url=endpoint_url,
        config=botocore.client.Config(signature_version="s3v4"),
    )


def _assert_sigv4(url):
    params = parse_qs(urlparse(url).query)
    assert params["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "X-Amz-Signature" in params


@pytest.fixture
def _presigned_url_endpoint_url(monkeypatch):
    """Freeze the signing time, and give the URLs an endpoint other than the storage's."""
    now = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    monkeypatch.setattr("botocore.auth.get_current_datetime", lambda: now)
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", PRESIGNED_URL_ENDPOINT_URL)


def test_build_s3_path_private():
    entity_id = 123456
    result = test_module.build_s3_path(
        vlab_id=VIRTUAL_LAB_ID,
        proj_id=PROJECT_ID,
        entity_type=EntityType.cell_morphology,
        entity_id=entity_id,
        filename="a/b/c.txt",
        is_public=False,
    )
    assert result == (
        f"private/{VIRTUAL_LAB_ID}/{PROJECT_ID}/assets/cell_morphology/{entity_id}/a/b/c.txt"
    )


def test_build_s3_path_public():
    entity_id = 123456
    result = test_module.build_s3_path(
        vlab_id=VIRTUAL_LAB_ID,
        proj_id=PROJECT_ID,
        entity_type=EntityType.cell_morphology,
        entity_id=entity_id,
        filename="a/b/c.txt",
        is_public=True,
    )
    assert result == (
        f"public/{VIRTUAL_LAB_ID}/{PROJECT_ID}/assets/cell_morphology/{entity_id}/a/b/c.txt"
    )


@pytest.mark.parametrize(
    ("filesize", "preferred_part_count", "expected_part_size", "expected_part_count"),
    [
        # preferred count below min
        (
            50 * 1024**2,
            1,
            # clipped to min part count
            math.ceil(50 * 1024**2 / settings.S3_MULTIPART_UPLOAD_MIN_PARTS),
            settings.S3_MULTIPART_UPLOAD_MIN_PARTS,
        ),
        # preferred count above max
        (
            1024**4,
            300_000,
            # part count clipped to max parts
            math.ceil((1024**4) / settings.S3_MULTIPART_UPLOAD_MAX_PARTS),
            settings.S3_MULTIPART_UPLOAD_MAX_PARTS,
        ),
        # filesize smaller than min part size
        (
            settings.S3_MULTIPART_UPLOAD_MIN_PART_SIZE // 2,
            5,
            settings.S3_MULTIPART_UPLOAD_MIN_PART_SIZE,
            1,  # only one part needed
        ),
        # filesize larger than max part size (forces part count up)
        (
            settings.S3_MULTIPART_UPLOAD_MAX_PART_SIZE * 10 + 123,
            5,
            settings.S3_MULTIPART_UPLOAD_MAX_PART_SIZE,
            11,  # ceil(10 + 123 / max_part_size)
        ),
        # exact multiple of preferred part count
        (
            50 * 1024**2,
            5,
            math.ceil(50 * 1024 * 1024 / 5),
            5,
        ),
        # rounding up part size
        (
            50 * 1024**2 + 1,
            5,
            math.ceil((50 * 1024 * 1024 + 1) / 5),
            5,
        ),
        # small file, preferred part count large
        (
            1024**2,
            100,
            settings.S3_MULTIPART_UPLOAD_MIN_PART_SIZE,
            1,
        ),
        # huge file, preferred part count very small
        (
            500 * 1024**3,
            1,
            settings.S3_MULTIPART_UPLOAD_MAX_PART_SIZE,
            math.ceil(500 * 1024**3 / settings.S3_MULTIPART_UPLOAD_MAX_PART_SIZE),
        ),
    ],
    ids=[
        "preferred-count-below-min",
        "preferred-count-above-max",
        "filesize-smaller-min-part-size",
        "filesize-larger-max-part-size",
        "exact-multiple-of-preferred-part-count",
        "rounding-up-part-size",
        "small-file-preferred-part-count-large",
        "huge-file-preferred-part-count-very-small",
    ],
)
def test_multipart_compute_upload_plan(
    filesize, preferred_part_count, expected_part_size, expected_part_count
):
    part_size, part_count = test_module.multipart_compute_upload_plan(
        filesize=filesize, preferred_part_count=preferred_part_count
    )

    # check part count respects limits
    assert (
        settings.S3_MULTIPART_UPLOAD_MIN_PARTS
        <= part_count
        <= settings.S3_MULTIPART_UPLOAD_MAX_PARTS
    )

    # check part size respects limits
    assert (
        settings.S3_MULTIPART_UPLOAD_MIN_PART_SIZE
        <= part_size
        <= settings.S3_MULTIPART_UPLOAD_MAX_PART_SIZE
    )

    # check computed values match expectation
    assert part_size == expected_part_size
    assert part_count == expected_part_count

    # sanity check: all parts cover the full filesize
    assert part_count * part_size >= filesize


def test_validate_multipart_filesize():
    """Test validate_multipart_filesize function."""
    max_size = settings.S3_MULTIPART_UPLOAD_MAX_SIZE
    assert test_module.validate_multipart_filesize(max_size) is True
    assert test_module.validate_multipart_filesize(max_size + 1) is False


def test_ensure_directory_prefix():
    assert test_module.ensure_directory_prefix("foo") == "foo/"
    assert test_module.ensure_directory_prefix("foo/") == "foo/"
    assert test_module.ensure_directory_prefix("a/b/c") == "a/b/c/"


def test_convert_s3_path_visibility_private_to_public():
    path = "private/vlab/proj/assets/morph/1/file.asc"
    result = test_module.convert_s3_path_visibility(path, public=True)
    assert result == "public/vlab/proj/assets/morph/1/file.asc"


def test_convert_s3_path_visibility_public_to_private():
    path = "public/vlab/proj/assets/morph/1/file.asc"
    result = test_module.convert_s3_path_visibility(path, public=False)
    assert result == "private/vlab/proj/assets/morph/1/file.asc"


def test_convert_s3_path_visibility_wrong_prefix():
    with pytest.raises(ValueError, match="must start with"):
        test_module.convert_s3_path_visibility("public/file.txt", public=True)
    with pytest.raises(ValueError, match="must start with"):
        test_module.convert_s3_path_visibility("private/file.txt", public=False)


def test_copy_file(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "src/file.txt", b"hello")

    result = test_module.copy_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/file.txt",
        dst_key="dst/file.txt",
    )

    assert result is True
    assert _read(s3, bucket, "dst/file.txt") == b"hello"
    assert _exists(s3, bucket, "src/file.txt")


def test_copy_file_source_missing(s3, s3_internal_bucket):
    bucket = s3_internal_bucket

    result = test_module.copy_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/nonexistent.txt",
        dst_key="dst/nonexistent.txt",
    )

    assert result is False


def test_move_file(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "src/move.txt", b"move me")

    result = test_module.move_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/move.txt",
        dst_key="dst/move.txt",
        size=7,
        dry_run=False,
    )

    assert result.size == 7
    assert result.error is None
    assert _read(s3, bucket, "dst/move.txt") == b"move me"
    assert not _exists(s3, bucket, "src/move.txt")


def test_move_file_dry_run(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "src/dry.txt", b"stay")

    result = test_module.move_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/dry.txt",
        dst_key="dst/dry.txt",
        size=4,
        dry_run=True,
    )

    assert result.size == 4
    assert result.error is None
    assert _exists(s3, bucket, "src/dry.txt")
    assert not _exists(s3, bucket, "dst/dry.txt")


def test_move_file_same_src_dst(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    with pytest.raises(ValueError, match="Source and destination cannot be the same"):
        test_module.move_file(
            s3,
            src_bucket_name=bucket,
            dst_bucket_name=bucket,
            src_key="same.txt",
            dst_key="same.txt",
            size=1,
            dry_run=False,
        )


def test_move_file_already_moved(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "dst/already.txt", b"already there")

    result = test_module.move_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/already.txt",
        dst_key="dst/already.txt",
        size=13,
        dry_run=False,
    )

    assert result.size == 13
    assert result.error is None
    assert _read(s3, bucket, "dst/already.txt") == b"already there"


def test_move_file_source_missing_dest_missing(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    result = test_module.move_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/gone.txt",
        dst_key="dst/gone.txt",
        size=1,
        dry_run=False,
    )

    assert result.size == 1
    assert result.error is not None
    assert "Failed to get object" in result.error


def test_move_file_copy_failure(s3, s3_internal_bucket, monkeypatch):
    """Test move_file when copy_file fails after head_object succeeds."""
    bucket = s3_internal_bucket
    _upload(s3, bucket, "src/copy_fail.txt", b"data")

    copy_file_mock = Mock(return_value=False)
    monkeypatch.setattr(test_module, "copy_file", copy_file_mock)
    result = test_module.move_file(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="src/copy_fail.txt",
        dst_key="dst/copy_fail.txt",
        size=4,
        dry_run=False,
    )

    assert copy_file_mock.call_count == 1
    assert result.size == 4
    assert result.error is not None
    assert "Failed to copy object" in result.error
    # source file should still exist since copy failed
    assert _exists(s3, bucket, "src/copy_fail.txt")


def test_move_directory(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "srcdir/a.txt", b"aaa")
    _upload(s3, bucket, "srcdir/b.txt", b"bb")

    result = test_module.move_directory(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="srcdir",
        dst_key="dstdir",
        dry_run=False,
    )

    assert result.file_count == 2
    assert result.size == 5
    assert _read(s3, bucket, "dstdir/a.txt") == b"aaa"
    assert _read(s3, bucket, "dstdir/b.txt") == b"bb"
    assert not _exists(s3, bucket, "srcdir/a.txt")
    assert not _exists(s3, bucket, "srcdir/b.txt")


def test_move_directory_dry_run(s3, s3_internal_bucket):
    bucket = s3_internal_bucket
    _upload(s3, bucket, "srcdir2/c.txt", b"ccc")

    result = test_module.move_directory(
        s3,
        src_bucket_name=bucket,
        dst_bucket_name=bucket,
        src_key="srcdir2",
        dst_key="dstdir2",
        dry_run=True,
    )

    assert result.file_count == 1
    assert result.size == 3
    assert _exists(s3, bucket, "srcdir2/c.txt")
    assert not _exists(s3, bucket, "dstdir2/c.txt")


def test_upload_to_s3_single_part(s3, s3_internal_bucket):
    data = b"single part content"
    expected = hashlib.sha256(data).hexdigest()

    result = test_module.upload_to_s3_single_part(
        s3,
        file_obj=io.BytesIO(data),
        bucket_name=s3_internal_bucket,
        s3_key="single/part.txt",
        content_type="text/plain",
    )

    assert result == expected
    assert _read(s3, s3_internal_bucket, "single/part.txt") == data
    head = s3.head_object(Bucket=s3_internal_bucket, Key="single/part.txt")
    assert head["ContentType"] == "text/plain"
    # sanity: the returned digest is what S3 stored
    head = s3.head_object(Bucket=s3_internal_bucket, Key="single/part.txt", ChecksumMode="ENABLED")
    assert base64.b64decode(head["ChecksumSHA256"]).hex() == result


def test_upload_to_s3_single_part_upload_error():
    """put_object raising is caught and reported as a failed upload."""
    s3_client = Mock()
    s3_client.put_object.side_effect = botocore.exceptions.ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "PutObject"
    )

    result = test_module.upload_to_s3_single_part(
        s3_client,
        file_obj=io.BytesIO(b"data"),
        bucket_name="bucket",
        s3_key="key.txt",
        content_type="text/plain",
    )

    assert result is None


def test_upload_to_s3_single_part_missing_checksum():
    """A response without ChecksumSHA256 is treated as a failed upload."""
    s3_client = Mock()
    s3_client.put_object.return_value = {}

    result = test_module.upload_to_s3_single_part(
        s3_client,
        file_obj=io.BytesIO(b"data"),
        bucket_name="bucket",
        s3_key="key.txt",
        content_type="text/plain",
    )

    assert result is None


def test_get_s3_client_presigns(monkeypatch):
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", None)
    internal = test_module.get_s3_client(storages[StorageType.aws_s3_internal])
    open_ = test_module.get_s3_client(storages[StorageType.aws_s3_open])

    internal_url = test_module.generate_presigned_url(
        internal, operation="get_object", bucket_name="bucket", s3_key="a/b.txt"
    )
    open_url = test_module.generate_presigned_url(
        open_, operation="get_object", bucket_name="bucket", s3_key="a/b.txt"
    )

    assert internal_url is not None
    _assert_sigv4(internal_url)
    assert open_url is not None
    assert not urlparse(open_url).query


def test_presign_client_without_endpoint_url_is_the_storage_client(monkeypatch):
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", None)
    s3_client = _sigv4_client(STORAGE_ENDPOINT_URL)

    assert test_module._presign_client(s3_client) is s3_client


@pytest.mark.usefixtures("_presigned_url_endpoint_url")
def test_presign_client_with_endpoint_url_keeps_unsigned():
    unsigned = boto3.client(
        "s3",
        region_name="us-west-2",
        endpoint_url=STORAGE_ENDPOINT_URL,
        config=botocore.client.Config(signature_version=botocore.UNSIGNED),
    )

    url = test_module.generate_presigned_url(
        unsigned, operation="get_object", bucket_name="bucket", s3_key="a/b.txt"
    )

    assert url == f"{PRESIGNED_URL_ENDPOINT_URL}/bucket/a/b.txt"


@pytest.mark.usefixtures("_presigned_url_endpoint_url")
@pytest.mark.parametrize(
    ("operation", "params", "presign"),
    [
        (
            "get_object",
            {},
            lambda client: test_module.generate_presigned_url(
                client, operation="get_object", bucket_name="bucket", s3_key="a/b.txt"
            ),
        ),
        (
            "put_object",
            {},
            lambda client: test_module.generate_presigned_url(
                client, operation="put_object", bucket_name="bucket", s3_key="a/b.txt"
            ),
        ),
        (
            "upload_part",
            {"UploadId": "upload-id", "PartNumber": 1},
            lambda client: test_module.multipart_upload_create_part_presigned_url(
                client, bucket="bucket", s3_key="a/b.txt", upload_id="upload-id", part_number=1
            ),
        ),
    ],
)
def test_presigned_url_is_signed_for_the_presigned_url_endpoint_url(operation, params, presign):
    url = presign(_sigv4_client(STORAGE_ENDPOINT_URL))

    expected = _sigv4_client(PRESIGNED_URL_ENDPOINT_URL).generate_presigned_url(
        operation,
        Params={"Bucket": "bucket", "Key": "a/b.txt", **params},
        ExpiresIn=settings.S3_PRESIGNED_URL_EXPIRATION,
    )
    assert url == expected
    _assert_sigv4(url)


def test_generate_presigned_url_without_endpoint_url(s3, s3_internal_bucket, monkeypatch):
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", None)

    url = test_module.generate_presigned_url(
        s3, operation="get_object", bucket_name=s3_internal_bucket, s3_key="some/key.txt"
    )

    assert url is not None
    assert urlparse(url).netloc == f"{s3_internal_bucket}.s3.amazonaws.com"
    _assert_sigv4(url)


def test_multipart_upload_create_part_presigned_url_without_endpoint_url(
    s3, s3_internal_bucket, monkeypatch
):
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", None)
    upload_id = test_module.multipart_upload_initiate(
        s3,
        bucket=s3_internal_bucket,
        s3_key="some/key2.txt",
        content_type="application/octet-stream",
    )

    url = test_module.multipart_upload_create_part_presigned_url(
        s3,
        bucket=s3_internal_bucket,
        s3_key="some/key2.txt",
        upload_id=upload_id,
        part_number=1,
    )

    assert urlparse(url).netloc == f"{s3_internal_bucket}.s3.amazonaws.com"
    _assert_sigv4(url)


@pytest.mark.usefixtures("_presigned_url_endpoint_url")
def test_presigned_put_url_for_bytes_is_signed_for_the_presigned_url_endpoint_url():
    digest = hashlib.sha256(b"x").hexdigest()
    checksum = base64.b64encode(bytes.fromhex(digest)).decode()

    url, _headers = test_module.generate_presigned_put_url_for_bytes(
        _sigv4_client(STORAGE_ENDPOINT_URL),
        bucket_name="bucket",
        s3_key="a/b.txt",
        size=1,
        sha256_hex=digest,
        content_type="text/plain",
        inline=True,
        expires_in=60,
    )

    params = {
        "Bucket": "bucket",
        "Key": "a/b.txt",
        "IfNoneMatch": "*",
        "ContentLength": 1,
        "ContentType": "text/plain",
        "ContentDisposition": "inline; filename*=UTF-8''b.txt",
        "ChecksumSHA256": checksum,
    }
    expected = _sigv4_client(PRESIGNED_URL_ENDPOINT_URL).generate_presigned_url(
        "put_object", Params=params, ExpiresIn=60
    )
    assert url == expected
    _assert_sigv4(url)


def test_presigned_put_url_for_bytes_pins_the_saved_name():
    _url, headers = test_module.generate_presigned_put_url_for_bytes(
        _sigv4_client(),
        bucket_name="bucket",
        s3_key="a/évil name;x.html",
        size=1,
        sha256_hex=hashlib.sha256(b"x").hexdigest(),
        content_type="text/html",
        inline=False,
        expires_in=60,
    )

    assert headers["Content-Disposition"] == (
        "attachment; filename*=UTF-8''%C3%A9vil%20name%3Bx.html"
    )


def test_presigned_put_url_for_bytes_is_virtual_hosted_on_aws(monkeypatch):
    monkeypatch.setattr(settings, "S3_PRESIGNED_URL_ENDPOINT_URL", None)
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("AWS_ENDPOINT_URL_S3", raising=False)

    url, _headers = test_module.generate_presigned_put_url_for_bytes(
        _sigv4_client(),
        bucket_name="bucket",
        s3_key="a/b.txt",
        size=1,
        sha256_hex=hashlib.sha256(b"x").hexdigest(),
        content_type="text/plain",
        inline=True,
        expires_in=60,
    )

    assert url.startswith("https://bucket.s3.amazonaws.com/a/b.txt?")
    _assert_sigv4(url)


def test_delete_objects_batch_all_succeed(s3, s3_internal_bucket):
    """All keys are deleted; no failures are reported."""
    keys = [f"batch/file_{i}.txt" for i in range(5)]
    for key in keys:
        _upload(s3, s3_internal_bucket, key, b"x")

    failed = test_module.delete_objects_batch(s3, bucket_name=s3_internal_bucket, keys=keys)

    assert failed == []
    for key in keys:
        assert not _exists(s3, s3_internal_bucket, key)


def test_delete_objects_batch_chunks_over_1000(s3, s3_internal_bucket, monkeypatch):
    """More than one chunk is issued when keys exceed the per-request limit."""
    # shrink the limit so the test stays fast while still exercising chunking
    monkeypatch.setattr(test_module, "S3_DELETE_OBJECTS_MAX_KEYS", 2)
    keys = [f"chunk/file_{i}.txt" for i in range(5)]
    for key in keys:
        _upload(s3, s3_internal_bucket, key, b"x")

    delete_objects_spy = Mock(wraps=s3.delete_objects)
    monkeypatch.setattr(s3, "delete_objects", delete_objects_spy)

    failed = test_module.delete_objects_batch(s3, bucket_name=s3_internal_bucket, keys=keys)

    assert failed == []
    # ceil(5 / 2) == 3 calls
    assert delete_objects_spy.call_count == 3
    for key in keys:
        assert not _exists(s3, s3_internal_bucket, key)


def test_delete_objects_batch_reports_errors_without_raising():
    """Per-key errors from S3 are returned as failed keys, not raised."""
    s3_client = Mock()
    s3_client.delete_objects.return_value = {
        "Deleted": [{"Key": "a.txt"}],
        "Errors": [{"Key": "b.txt", "Code": "AccessDenied", "Message": "denied"}],
    }

    failed = test_module.delete_objects_batch(
        s3_client, bucket_name="bucket", keys=["a.txt", "b.txt"]
    )

    assert failed == ["b.txt"]


def test_delete_objects_batch_client_error_returns_chunk():
    """If delete_objects itself raises, the whole chunk is reported as failed, not raised."""
    s3_client = Mock()
    s3_client.delete_objects.side_effect = RuntimeError("boom")

    failed = test_module.delete_objects_batch(
        s3_client, bucket_name="bucket", keys=["a.txt", "b.txt"]
    )

    assert set(failed) == {"a.txt", "b.txt"}


def test_current_version_id(s3, s3_internal_bucket):
    key = f"doc-{uuid.uuid4()}.md"
    assert test_module.current_version_id(s3, bucket_name=s3_internal_bucket, s3_key=key) is None
    put = s3.put_object(Bucket=s3_internal_bucket, Key=key, Body=b"v1")

    found = test_module.current_version_id(s3, bucket_name=s3_internal_bucket, s3_key=key)

    assert found == put["VersionId"]


@pytest.mark.parametrize("version_id", [None, "null"])
def test_current_version_id_without_an_own_version(version_id):
    s3_client = Mock()
    s3_client.head_object.return_value = {} if version_id is None else {"VersionId": version_id}

    assert test_module.current_version_id(s3_client, bucket_name="b", s3_key="k") is None


def test_current_version_id_raises_other_errors():
    s3_client = Mock()
    s3_client.head_object.side_effect = botocore.exceptions.ClientError(
        {"Error": {"Code": "403"}}, "HeadObject"
    )

    with pytest.raises(botocore.exceptions.ClientError):
        test_module.current_version_id(s3_client, bucket_name="b", s3_key="k")


def test_delete_version_deletes_only_that_version(s3, s3_internal_bucket):
    key = f"doc-{uuid.uuid4()}.md"
    old = s3.put_object(Bucket=s3_internal_bucket, Key=key, Body=b"v1")["VersionId"]
    new = s3.put_object(Bucket=s3_internal_bucket, Key=key, Body=b"v2")["VersionId"]

    assert test_module.delete_version(
        s3, bucket_name=s3_internal_bucket, s3_key=key, version_id=old
    )

    versions = s3.list_object_versions(Bucket=s3_internal_bucket, Prefix=key)
    assert [v["VersionId"] for v in versions["Versions"]] == [new]
    assert "DeleteMarkers" not in versions


def test_delete_version_reports_errors_without_raising():
    s3_client = Mock()
    s3_client.delete_object.side_effect = RuntimeError("boom")

    assert not test_module.delete_version(s3_client, bucket_name="b", s3_key="k", version_id="v")


def test_delete_directory_storage_objects_removes_all(s3, s3_internal_bucket):
    """Every object under the directory prefix is removed, including nested keys."""
    prefix = "private/vlab/proj/assets/dir/entity-123"
    for key in ["a.txt", "b.txt", "nested/c.txt"]:
        _upload(s3, s3_internal_bucket, f"{prefix}/{key}", b"data")
    # a sibling prefix must NOT be touched
    _upload(s3, s3_internal_bucket, f"{prefix}_other/x.txt", b"keep")

    test_module.delete_directory_storage_objects(
        storage_type=StorageType.aws_s3_internal,
        s3_prefix=prefix,
        storage_client_factory=lambda _storage: s3,
    )

    for key in ["a.txt", "b.txt", "nested/c.txt"]:
        assert not _exists(s3, s3_internal_bucket, f"{prefix}/{key}")
    # the promiscuous sibling prefix survived thanks to ensure_directory_prefix
    assert _exists(s3, s3_internal_bucket, f"{prefix}_other/x.txt")


def test_delete_directory_storage_objects_empty_prefix_is_noop(s3, s3_internal_bucket):
    """An empty / suspiciously short prefix is refused without deleting anything."""
    _upload(s3, s3_internal_bucket, "something/keep.txt", b"keep")

    delete_objects_spy = Mock(wraps=s3.delete_objects)
    s3.delete_objects = delete_objects_spy

    test_module.delete_directory_storage_objects(
        storage_type=StorageType.aws_s3_internal,
        s3_prefix="",
        storage_client_factory=lambda _storage: s3,
    )

    delete_objects_spy.assert_not_called()
    assert _exists(s3, s3_internal_bucket, "something/keep.txt")


def test_delete_directory_storage_objects_open_storage_is_noop(s3, s3_open_bucket):
    """Deletion never touches an open (public) storage."""
    prefix = "public/vlab/proj/assets/dir/entity-456"
    _upload(s3, s3_open_bucket, f"{prefix}/a.txt", b"keep")

    test_module.delete_directory_storage_objects(
        storage_type=StorageType.aws_s3_open,
        s3_prefix=prefix,
        storage_client_factory=lambda _storage: s3,
    )

    assert _exists(s3, s3_open_bucket, f"{prefix}/a.txt")


def test_delete_directory_storage_objects_no_version_id_leaves_previous_version(
    s3, s3_internal_bucket
):
    """Delete leaves a delete marker; the previous version remains recoverable in S3."""
    prefix = "private/vlab/proj/assets/dir/entity-789"
    key = f"{prefix}/versioned.txt"
    _upload(s3, s3_internal_bucket, key, b"v1")

    test_module.delete_directory_storage_objects(
        storage_type=StorageType.aws_s3_internal,
        s3_prefix=prefix,
        storage_client_factory=lambda _storage: s3,
    )

    # current version is gone (head_object returns 404 on a delete marker)
    assert not _exists(s3, s3_internal_bucket, key)
    # but a non-current version still exists because no VersionId was passed on delete
    versions = s3.list_object_versions(Bucket=s3_internal_bucket, Prefix=key)
    assert any(v["Key"] == key for v in versions.get("Versions", []))


def test_delete_storage_objects(s3, s3_internal_bucket):
    keys = ["files/a.txt", "files/b.txt"]
    for key in keys:
        _upload(s3, s3_internal_bucket, key, b"x")

    test_module.delete_storage_objects(
        storage_type=StorageType.aws_s3_internal,
        s3_keys=keys,
        storage_client_factory=lambda _storage: s3,
    )

    for key in keys:
        assert not _exists(s3, s3_internal_bucket, key)


def test_delete_storage_objects_open_storage_is_noop(s3, s3_open_bucket):
    _upload(s3, s3_open_bucket, "files/open.txt", b"keep")

    test_module.delete_storage_objects(
        storage_type=StorageType.aws_s3_open,
        s3_keys=["files/open.txt"],
        storage_client_factory=lambda _storage: s3,
    )

    assert _exists(s3, s3_open_bucket, "files/open.txt")
