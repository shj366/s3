insert into sys_menu (id, title, name, path, sort, icon, type, component, perms, status, display, cache, link, remark, parent_id, created_time, updated_time)
values (2147651050637758464, 's3.menu', 'PluginS3', '/plugins/s3', 12, 'mdi:cloud-upload-outline', 1, '/plugins/s3/views/index', null, 1, 1, 1, '', null, null, now(), null);

insert into sys_menu (id, title, name, path, sort, icon, type, component, perms, status, display, cache, link, remark, parent_id, created_time, updated_time)
values
(2147651050641952768, '新增存储', 'AddS3Storage', null, 0, null, 2, null, 's3:storage:add', 1, 0, 1, '', null, 2147651050637758464, now(), null),
(2147651050646147072, '修改存储', 'EditS3Storage', null, 0, null, 2, null, 's3:storage:edit', 1, 0, 1, '', null, 2147651050637758464, now(), null),
(2147651050650341376, '删除存储', 'DeleteS3Storage', null, 0, null, 2, null, 's3:storage:del', 1, 0, 1, '', null, 2147651050637758464, now(), null),
(2147651050654535680, '文件上传', 'UploadS3File', null, 0, null, 2, null, 's3:file:upload', 1, 0, 1, '', null, 2147651050637758464, now(), null),
(2147651050658731008, '文件删除', 'DeleteS3File', null, 0, null, 2, null, 's3:file:del', 1, 0, 1, '', null, 2147651050637758464, now(), null),
(2147651050662925312, '文件管理', 'S3FileManagement', '/plugins/s3/files', 13, null, 1, '/plugins/s3/views/manager/index', null, 1, 0, 1, '', null, null, now(), null);

insert into sys_role_menu (role_id, menu_id)
select role_access.role_id, file_menu.id
from sys_role_menu as role_access
join sys_menu as parent_menu on parent_menu.id = role_access.menu_id and parent_menu.name = 'PluginS3'
join sys_menu as file_menu on file_menu.name = 'S3FileManagement';
