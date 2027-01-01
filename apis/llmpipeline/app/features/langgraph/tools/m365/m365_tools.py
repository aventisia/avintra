"""LangGraph tool schemas for the built-in application-access Microsoft 365 tools."""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import tool

Importance = Literal["Low", "Normal", "High"]
ContentType = Literal["Text", "HTML"]


@tool
async def avintra_m365_outlook_send_email(
    to: str,
    subject: str | None = None,
    content: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    content_type: ContentType | None = None,
    importance: Importance | None = None,
    mailbox: str | None = None,
) -> dict:
    """Send an email from the mailbox.

    Args:
        to: Recipient addresses separated by semicolons.
        subject: Subject line.
        content: Email body.
        cc: CC addresses separated by semicolons.
        bcc: BCC addresses separated by semicolons.
        content_type: Body format.
        importance: Importance of the email.
        mailbox: Mailbox to send from.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_reply_email(
    message_id: str,
    comment: str | None = None,
    reply_all: bool = False,
    mailbox: str | None = None,
) -> dict:
    """Reply to an email in the mailbox.

    Args:
        message_id: ID of the email, as returned by a list action.
        comment: Reply text.
        reply_all: Reply to every recipient.
        mailbox: Mailbox holding the email.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_forward_email(
    message_id: str,
    to: str,
    comment: str | None = None,
    subject: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    mailbox: str | None = None,
) -> dict:
    """Forward an email from the mailbox.

    Args:
        message_id: ID of the email, as returned by a list action.
        to: Recipient addresses separated by semicolons.
        comment: Text added above the forwarded email.
        subject: New subject; the original is kept when omitted.
        cc: CC addresses separated by semicolons.
        bcc: BCC addresses separated by semicolons.
        mailbox: Mailbox holding the email.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_create_draft_email(
    to: str | None = None,
    subject: str | None = None,
    content: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    content_type: ContentType | None = None,
    importance: Importance | None = None,
    mailbox: str | None = None,
) -> dict:
    """Create a draft email in the mailbox.

    Args:
        to: Recipient addresses separated by semicolons.
        subject: Subject line.
        content: Email body.
        cc: CC addresses separated by semicolons.
        bcc: BCC addresses separated by semicolons.
        content_type: Body format.
        importance: Importance of the email.
        mailbox: Mailbox to hold the draft.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_update_draft_email(
    draft_id: str,
    to: str | None = None,
    subject: str | None = None,
    content: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    content_type: ContentType | None = None,
    importance: Importance | None = None,
    mailbox: str | None = None,
) -> dict:
    """Update a draft email.

    Args:
        draft_id: ID of the draft.
        to: Recipient addresses separated by semicolons.
        subject: Subject line.
        content: Email body.
        cc: CC addresses separated by semicolons.
        bcc: BCC addresses separated by semicolons.
        content_type: Body format.
        importance: Importance of the email.
        mailbox: Mailbox holding the draft.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_delete_draft_email(
    draft_id: str,
    mailbox: str | None = None,
) -> dict:
    """Delete a draft email.

    Args:
        draft_id: ID of the draft.
        mailbox: Mailbox holding the draft.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_send_draft_email(
    draft_id: str,
    mailbox: str | None = None,
) -> dict:
    """Send a draft email.

    Args:
        draft_id: ID of the draft.
        mailbox: Mailbox holding the draft.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_get_emails(
    folder_name: str | None = None,
    unread_only: bool | None = None,
    has_attachments: bool | None = None,
    subject_contains: str | None = None,
    from_address: str | None = None,
    received_after: str | None = None,
    received_before: str | None = None,
    top: int = 10,
    skip: int = 0,
    mailbox: str | None = None,
) -> dict:
    """List emails of the mailbox, optionally filtered.

    Args:
        folder_name: Folder to list, such as Inbox or Inbox/Reports.
        unread_only: Only unread emails.
        has_attachments: Only emails with attachments.
        subject_contains: Text the subject contains.
        from_address: Sender address.
        received_after: ISO 8601 date and time, such as 2026-01-31T00:00:00Z.
        received_before: ISO 8601 date and time.
        top: Number of emails to return, at most 50.
        skip: Number of emails to skip.
        mailbox: Mailbox to read.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_get_email_by_id(
    message_id: str,
    mailbox: str | None = None,
) -> dict:
    """Get one email with its body.

    Args:
        message_id: ID of the email, as returned by a list action.
        mailbox: Mailbox holding the email.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_get_emails_by_folder_name(
    folder_name: str,
    top: int = 10,
    skip: int = 0,
    mailbox: str | None = None,
) -> dict:
    """List the emails of one mail folder.

    Args:
        folder_name: Folder to list, such as Inbox or Inbox/Reports.
        top: Number of emails to return, at most 50.
        skip: Number of emails to skip.
        mailbox: Mailbox to read.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_move_email_to_folder(
    message_id: str,
    folder_name: str,
    mailbox: str | None = None,
) -> dict:
    """Move an email to another mail folder.

    Args:
        message_id: ID of the email.
        folder_name: Target folder, such as Archive or Inbox/Reports.
        mailbox: Mailbox holding the email.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_update_email_properties(
    message_id: str,
    is_read: bool,
    flag_status: Literal["notFlagged", "flagged", "complete"] | None = None,
    importance: Importance | None = None,
    categories: list[str] | None = None,
    mailbox: str | None = None,
) -> dict:
    """Update an email's read state, flag, importance and categories.

    Args:
        message_id: ID of the email.
        is_read: Whether the email is read. Keep its current value when not changing it.
        flag_status: Follow-up flag.
        importance: Importance of the email.
        categories: Category names replacing the current ones.
        mailbox: Mailbox holding the email.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_get_mail_folders(
    include_hidden_folders: bool | None = None,
    top: int = 50,
    skip: int = 0,
    mailbox: str | None = None,
) -> dict:
    """List the mail folders of the mailbox.

    Args:
        include_hidden_folders: Include hidden folders.
        top: Number of folders to return, at most 50.
        skip: Number of folders to skip.
        mailbox: Mailbox to read.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_get_mail_folder_by_name(
    folder_name: str,
    mailbox: str | None = None,
) -> dict:
    """Get one mail folder by name.

    Args:
        folder_name: Folder name or path, such as Inbox/Reports.
        mailbox: Mailbox to read.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_create_mail_folder(
    display_name: str,
    mailbox: str | None = None,
) -> dict:
    """Create a mail folder.

    Args:
        display_name: Name of the new folder.
        mailbox: Mailbox to hold the folder.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_rename_mail_folder(
    folder_name: str,
    display_name: str,
    mailbox: str | None = None,
) -> dict:
    """Rename a mail folder.

    Args:
        folder_name: Current folder name or path.
        display_name: New name.
        mailbox: Mailbox holding the folder.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_outlook_delete_mail_folder(
    folder_name: str,
    mailbox: str | None = None,
) -> dict:
    """Delete a mail folder.

    Args:
        folder_name: Folder name or path.
        mailbox: Mailbox holding the folder.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_get_site_by_path(site: str | None = None) -> dict:
    """Get the details of the SharePoint site.

    Args:
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_list_files_and_folders(
    folder_path: str | None = None,
    site: str | None = None,
) -> dict:
    """List the files and folders in the site's Documents library.

    Args:
        folder_path: Folder inside Documents, such as Reports/2026. Omit for the top level.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_get_file_by_path(
    path: str,
    site: str | None = None,
) -> dict:
    """Get the details of a file in the site's Documents library.

    Args:
        path: File path inside Documents, such as Reports/summary.docx.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_download_file(
    path: str,
    site: str | None = None,
) -> dict:
    """Read the text of a PDF, Word, Excel, CSV or text file in the site's Documents library.

    Args:
        path: File path inside Documents, such as Reports/summary.docx.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_upload_file(
    file_name: str,
    content: str,
    folder_path: str | None = None,
    site: str | None = None,
) -> dict:
    """Write a text file to the site's Documents library, replacing one with the same name.

    Args:
        file_name: Name with a .txt, .md, .csv, .json, .xml, .html, .yaml, .yml or .log extension.
        content: Text of the file.
        folder_path: Folder inside Documents. Omit for the top level.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_update_file_properties(
    path: str,
    new_name: str,
    site: str | None = None,
) -> dict:
    """Rename a file.

    Args:
        path: File path inside Documents.
        new_name: New file name.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_copy_file(
    path: str,
    destination_folder_path: str | None = None,
    new_name: str | None = None,
    destination_site: str | None = None,
    site: str | None = None,
) -> dict:
    """Copy a file.

    Args:
        path: File path inside Documents.
        destination_folder_path: Target folder inside Documents. Omit for the top level.
        new_name: Name of the copy.
        destination_site: Target site URL, when it differs from site.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_move_file(
    path: str,
    destination_folder_path: str | None = None,
    new_name: str | None = None,
    destination_site: str | None = None,
    site: str | None = None,
) -> dict:
    """Move a file.

    Args:
        path: File path inside Documents.
        destination_folder_path: Target folder inside Documents. Omit for the top level.
        new_name: New file name.
        destination_site: Target site URL, when it differs from site.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_delete_file(
    path: str,
    site: str | None = None,
) -> dict:
    """Delete a file.

    Args:
        path: File path inside Documents.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_check_out_file(
    path: str,
    site: str | None = None,
) -> dict:
    """Check a file out so others cannot change it.

    Args:
        path: File path inside Documents.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_check_in_file(
    path: str,
    comment: str | None = None,
    major_version: bool = False,
    site: str | None = None,
) -> dict:
    """Check a file in.

    Args:
        path: File path inside Documents.
        comment: Check-in comment.
        major_version: Publish a major version.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


@tool
async def avintra_m365_sharepoint_get_file_versions(
    path: str,
    site: str | None = None,
) -> dict:
    """List the version history of a file.

    Args:
        path: File path inside Documents.
        site: Site URL.
    """

    return {"status": "requires_backend_execution"}


M365_TOOLS = [
    avintra_m365_outlook_send_email,
    avintra_m365_outlook_reply_email,
    avintra_m365_outlook_forward_email,
    avintra_m365_outlook_create_draft_email,
    avintra_m365_outlook_update_draft_email,
    avintra_m365_outlook_delete_draft_email,
    avintra_m365_outlook_send_draft_email,
    avintra_m365_outlook_get_emails,
    avintra_m365_outlook_get_email_by_id,
    avintra_m365_outlook_get_emails_by_folder_name,
    avintra_m365_outlook_move_email_to_folder,
    avintra_m365_outlook_update_email_properties,
    avintra_m365_outlook_get_mail_folders,
    avintra_m365_outlook_get_mail_folder_by_name,
    avintra_m365_outlook_create_mail_folder,
    avintra_m365_outlook_rename_mail_folder,
    avintra_m365_outlook_delete_mail_folder,
    avintra_m365_sharepoint_get_site_by_path,
    avintra_m365_sharepoint_list_files_and_folders,
    avintra_m365_sharepoint_get_file_by_path,
    avintra_m365_sharepoint_download_file,
    avintra_m365_sharepoint_upload_file,
    avintra_m365_sharepoint_update_file_properties,
    avintra_m365_sharepoint_copy_file,
    avintra_m365_sharepoint_move_file,
    avintra_m365_sharepoint_delete_file,
    avintra_m365_sharepoint_check_out_file,
    avintra_m365_sharepoint_check_in_file,
    avintra_m365_sharepoint_get_file_versions,
]
