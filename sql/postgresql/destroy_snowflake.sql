delete from sys_menu where name in ('AddS3Storage', 'EditS3Storage', 'DeleteS3Storage', 'UploadS3File', 'DeleteS3File');

delete from sys_menu where name = 'PluginS3';

drop table if exists s3_storage;
