from __future__ import unicode_literals

import unittest

from nose.plugins.attrib import attr

from fs.test import FSTestCases

from fs_s3fs import S3FS

import boto3


class TestS3FS(FSTestCases, unittest.TestCase):
    """Test S3FS implementation from dir_path."""
    bucket_name = 'fsexample'
    s3 = boto3.resource('s3')
    client = boto3.client('s3')

    def make_fs(self):
        self._delete_bucket_contents()
        return S3FS(self.bucket_name)

    def _delete_bucket_contents(self):
        response = self.client.list_objects(
            Bucket=self.bucket_name
        )
        contents = response.get("Contents", ())
        for obj in contents:
            self.client.delete_object(
                Bucket=self.bucket_name,
                Key=obj["Key"]
            )


@attr('slow')
class TestS3FSSubDir(FSTestCases, unittest.TestCase):
    """Test S3FS implementation from dir_path."""
    bucket_name = 'fsexample'
    s3 = boto3.resource('s3')
    client = boto3.client('s3')

    def make_fs(self):
        self._delete_bucket_contents()
        self.s3.Object(self.bucket_name, 'subdirectory').put()
        return S3FS(self.bucket_name, dir_path='subdirectory')

    def _delete_bucket_contents(self):
        response = self.client.list_objects(
            Bucket=self.bucket_name
        )
        contents = response.get("Contents", ())
        for obj in contents:
            self.client.delete_object(
                Bucket=self.bucket_name,
                Key=obj["Key"]
            )


class TestS3FSHelpers(unittest.TestCase):

    def test_path_to_key(self):
        s3 = S3FS('foo')
        self.assertEqual(s3._path_to_key('foo.bar'), 'foo.bar')
        self.assertEqual(s3._path_to_key('foo/bar'), 'foo/bar')

    def test_path_to_key_subdir(self):
        s3 = S3FS('foo', '/dir')
        self.assertEqual(s3._path_to_key('foo.bar'), 'dir/foo.bar')
        self.assertEqual(s3._path_to_key('foo/bar'), 'dir/foo/bar')

    def test_upload_args(self):
        s3 = S3FS('foo', acl='acl', cache_control='cc')
        self.assertDictEqual(s3._get_upload_args('test.jpg'),
                             {'ACL': 'acl', 'CacheControl': 'cc', 'ContentType': 'image/jpeg'})
        self.assertDictEqual(s3._get_upload_args('test.mp3'),
                             {'ACL': 'acl', 'CacheControl': 'cc', 'ContentType': 'audio/mpeg'})
        self.assertDictEqual(s3._get_upload_args('test.json'),
                             {'ACL': 'acl', 'CacheControl': 'cc', 'ContentType': 'application/json'})
        self.assertDictEqual(s3._get_upload_args('unknown.unknown'),
                             {'ACL': 'acl', 'CacheControl': 'cc', 'ContentType': 'binary/octet-stream'})

    def test_scandir_details_uses_listing_without_head(self):
        """details/basic must not create per-file Object (HeadObject) lookups."""
        from datetime import datetime
        from unittest.mock import MagicMock, PropertyMock, patch

        from fs.time import datetime_to_epoch

        modified = datetime(2024, 1, 2, 3, 4, 5)
        listing = {
            "Contents": [
                {"Key": "sample00.vcf.gz", "Size": 10, "LastModified": modified},
                {"Key": "sample01.vcf.gz", "Size": 20, "LastModified": modified},
            ],
            "CommonPrefixes": [
                {"Prefix": "dir0/"},
            ],
        }

        s3fs = S3FS("bucket", strict=False)
        paginator = MagicMock()
        paginator.paginate.return_value = [listing]
        client = MagicMock()
        client.get_paginator.return_value = paginator
        s3_resource = MagicMock()

        with patch.object(S3FS, "client", new_callable=PropertyMock) as client_prop:
            client_prop.return_value = client
            with patch.object(S3FS, "s3", new_callable=PropertyMock) as s3_prop:
                s3_prop.return_value = s3_resource
                with patch.object(
                    S3FS, "_info_from_object", wraps=s3fs._info_from_object
                ) as info_from_object:
                    entries = list(
                        s3fs.scandir("/", namespaces=["details"], page=(0, 10))
                    )

        s3_resource.Object.assert_not_called()
        info_from_object.assert_not_called()
        self.assertEqual(
            [e.name for e in entries],
            ["dir0", "sample00.vcf.gz", "sample01.vcf.gz"],
        )
        self.assertTrue(entries[0].is_dir)
        self.assertFalse(entries[1].is_dir)
        self.assertEqual(entries[1].size, 10)
        self.assertEqual(
            entries[1].get("details", "modified"), datetime_to_epoch(modified)
        )
        self.assertEqual(entries[2].size, 20)

    def test_scandir_s3_namespace_still_loads_object(self):
        """s3 namespace needs HeadObject fields that are not in the listing."""
        from datetime import datetime
        from unittest.mock import MagicMock, PropertyMock, patch

        modified = datetime(2024, 1, 2, 3, 4, 5)
        listing = {
            "Contents": [
                {"Key": "sample00.vcf.gz", "Size": 10, "LastModified": modified},
            ],
            "CommonPrefixes": (),
        }

        s3fs = S3FS("bucket", strict=False)
        paginator = MagicMock()
        paginator.paginate.return_value = [listing]
        client = MagicMock()
        client.get_paginator.return_value = paginator

        fake_obj = MagicMock()
        fake_obj.key = "sample00.vcf.gz"
        fake_obj.last_modified = modified
        fake_obj.content_length = 10
        for attr in S3FS._object_attributes:
            getattr(fake_obj, attr)

        s3_resource = MagicMock()
        s3_resource.Object.return_value = fake_obj

        with patch.object(S3FS, "client", new_callable=PropertyMock) as client_prop:
            client_prop.return_value = client
            with patch.object(S3FS, "s3", new_callable=PropertyMock) as s3_prop:
                s3_prop.return_value = s3_resource
                entries = list(s3fs.scandir("/", namespaces=["s3", "details"]))

        s3_resource.Object.assert_called_once_with("bucket", "sample00.vcf.gz")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].name, "sample00.vcf.gz")
