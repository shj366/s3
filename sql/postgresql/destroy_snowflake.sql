delete from sys_role_menu where menu_id in (select id from sys_menu where name = 'S3FileManagement');

delete from sys_menu where name in ('AddS3Storage', 'EditS3Storage', 'DeleteS3Storage', 'UploadS3File', 'DeleteS3File', 'S3FileManagement');

delete from sys_menu where name = 'PluginS3';

drop table if exists s3_storage;
