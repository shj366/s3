do $$
declare
    s3_menu_id bigint;
begin
    insert into sys_menu (title, name, path, sort, icon, type, component, perms, status, display, cache, link, remark, parent_id, created_time, updated_time)
    values ('s3.menu', 'PluginS3', '/plugins/s3', 12, 'mdi:cloud-upload-outline', 1, '/plugins/s3/views/index', null, 1, 1, 1, '', null, null, now(), null)
    returning id into s3_menu_id;

    insert into sys_menu (title, name, path, sort, icon, type, component, perms, status, display, cache, link, remark, parent_id, created_time, updated_time)
    values
    ('新增存储', 'AddS3Storage', null, 0, null, 2, null, 's3:storage:add', 1, 0, 1, '', null, s3_menu_id, now(), null),
    ('修改存储', 'EditS3Storage', null, 0, null, 2, null, 's3:storage:edit', 1, 0, 1, '', null, s3_menu_id, now(), null),
    ('删除存储', 'DeleteS3Storage', null, 0, null, 2, null, 's3:storage:del', 1, 0, 1, '', null, s3_menu_id, now(), null),
    ('文件上传', 'UploadS3File', null, 0, null, 2, null, 's3:file:upload', 1, 0, 1, '', null, s3_menu_id, now(), null),
    ('文件删除', 'DeleteS3File', null, 0, null, 2, null, 's3:file:del', 1, 0, 1, '', null, s3_menu_id, now(), null);

    insert into sys_menu (title, name, path, sort, icon, type, component, perms, status, display, cache, link, remark, parent_id, created_time, updated_time)
    values ('文件管理', 'S3FileManagement', '/plugins/s3/files', 13, null, 1, '/plugins/s3/views/manager/index', null, 1, 0, 1, '', null, null, now(), null);

    insert into sys_role_menu (role_id, menu_id)
    select role_access.role_id, file_menu.id
    from sys_role_menu as role_access
    join sys_menu as parent_menu on parent_menu.id = role_access.menu_id and parent_menu.name = 'PluginS3'
    join sys_menu as file_menu on file_menu.name = 'S3FileManagement';
end $$;

select setval(pg_get_serial_sequence('sys_menu', 'id'), coalesce(max(id), 0) + 1, true) from sys_menu;
