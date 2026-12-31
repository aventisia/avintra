The **Skills** page (**Configure → Skills**) lets you create and manage skills — reusable packages of instructions and files that agents can use. Skills let you package a behavior once and reuse it across many agents.

## Purpose

Skills encapsulate a specific capability or instruction set. Instead of repeating the same logic in every agent, define it once as a skill and have multiple agents use it. This keeps your automations consistent and easier to maintain.

## Dev and Prod

Every Configure page has a **Dev** / **Prod** switch next to the **Configure** heading in the sidebar. It chooses which environment's skills you see and change. In **Prod**, a "You're in PROD mode" banner appears and create and delete actions are locked; skill file edits, adds, file and folder renames, deletes, script settings and version reverts are locked too.

## The list tabs

- **All** — your own skills and the skills shared with you.
- **Library** — ready-made skills provided by Avintra. These are read-only.

## Folders

Folders group related skills so a long list is easier to browse. Each skills page lists folders first, then the skills that are in no folder. A folder shows its name, its description and how many of the skills on that tab are inside it. Clicking a folder opens a page with its skills, a search that covers only that folder, and a breadcrumb back to the list and tab you came from.

- **Who manages folders.** Super admins create, edit and delete platform folders on the platform **Skills library**. Tenant admins and orchestration managers create, edit and delete tenant folders on the tenant **Skills library**, on its **Tenant** tab. Platform folders appear in every tenant and are marked **Global**; they cannot be edited or deleted from a tenant. Everyone on **Configure → Skills** sees both kinds of folders but cannot create, edit or delete them. The server refuses folder changes from anyone without the required role.
- **Folder names and merging.** A folder name is required, up to 50 characters, and unique ignoring case within its scope. A tenant folder cannot take a platform folder's name or another folder name in the same tenant. If a super admin creates or renames a platform folder to a name a tenant already uses, that tenant's folder merges into the platform folder: its skills move into the platform folder and the tenant folder disappears. Descriptions are up to 250 characters.
- **Which folders a skill can use.** Platform skills can go only in platform folders. Tenant skills and your own custom skills can go in platform folders or your own tenant's folders. No skill can go in another tenant's folder. Folders are one level deep and a skill belongs to one folder or none.
- **Creating in a folder.** The **Create skill** dialog, for both **Custom** and **GitHub** imports, has an optional **Folder** picker listing the folders the skill can use. Creating a skill from inside a folder preselects that folder.
- **Moving skills.** A skill's **⋮** menu has **Move to folder…**, and **Remove from folder** when the skill is in a folder. You can also drag a skill card onto a folder. Moving your own custom skill requires Owner or Edit access to it. Any tenant admin or orchestration manager can move any tenant skill, and any super admin can move any platform skill. In **Prod**, moving follows the same OM-only rule as other edits.
- **Searching.** Searching a skills page finds matching folders and matching skills in any folder; a skill found inside a folder shows its folder's name. Searching inside a folder covers only that folder.
- **Library tabs.** The **Library** tab and the tenant library's **Platform** tab are read-only and hide folders with nothing in them. On the **Library** tab, tenant and platform skills filed under the same folder appear together in one folder.
- **Deleting a folder.** Deleting a folder asks for confirmation, states how many skills it holds, and returns its skills to the unfiled list. No skill is deleted. Deleting a platform folder counts skills across all tenants and users without naming them.
- **Folders never grant access.** People see only the skills they could already see, so a folder's count can differ from person to person. Folders do not affect version history: reverting a skill leaves it in its current folder. Existing skills start in no folder. Publishing an agent that creates a skill's **Prod** copy puts the copy in the **Dev** skill's folder; after that, moving one does not move the other.

## The cards

Skills are displayed as **cards** in a grid (not a table). Each card shows:

- **Name** — the skill's name. Click the card to open it.
- **Description** — what the skill does.

## Row actions (the three dots)

Each card has a **⋮** menu with actions such as:

- **Open** — view the skill and its files.
- **Edit** — change the skill's description.
- **Move to folder…** — move the skill into a folder you can use.
- **Remove from folder** — return the skill to the unfiled list.
- **Assign agents** — choose which agents can use the skill.
- **Share** — share the skill with other users.
- **Delete** — remove the skill.
- **Remove access** — removes a skill shared with you from your list.

Library skills only offer **Open**, the folder actions you are allowed to use, and the library enable or disable toggles.

## Creating a skill

Click the **Create skill** button. Fill in:

- **Unique name** — _Required._ A unique, descriptive name.
- **Description** — _Optional_, but recommended.
- **Folder** — _Optional._ Pick an existing folder, or leave it as **No folder**. Inside a folder, that folder is preselected.

After creating the skill, open it and use **Add file** to upload the files that define what the skill does.

## Skill details

Opening a skill shows a header with its live name and description, status and access badges, **Download** and **Add file** (for managers), with no actions menu. Under the header are two views:

- **Contents** — the default split workspace. The left pane groups stored paths into expandable folders and files, with root `SKILL.md` pinned first and folder file counts shown. Folders exist only while they hold files, so deleting a folder's last file removes the folder. Selecting a file shows its path, type and actions above its content on the right.
- **Version history** — the list of saved versions for the skill.

### Viewing and editing files

Select a file in the Contents tree to open it in preview/read-only mode. Markdown files, including `SKILL.md`, render formatted content with YAML front matter shown as metadata; other text and code files show syntax-highlighted content that cannot be edited until Edit is chosen. Users who can manage the skill get an **Edit / Preview** switch in the file header to switch the selected file into editing mode for Markdown, Python, JavaScript/TypeScript, JSON, YAML, Shell, PowerShell, CSV and plain text. The file header shows an unsaved-changes marker and a **Save changes** action. Switching files or views, or leaving the page with unsaved edits, asks before discarding them. Read-only viewers and Prod-locked users see preview only and get no edit controls.

Rename a file or folder inline from the Contents tree: right-click its row, choose **Rename**, edit the name in the row, then click away or press Enter to save (Escape discards). An invalid name shows an inline error and keeps the editor focused so you can correct it or press Escape. File renames keep the folder path and the file's content and script settings, validate the path, duplicate names ignoring case and root `SKILL.md` protection, and record a version such as “Renamed scripts/old.py to scripts/new.py”. Folder renames keep the parent folder path, move all files under the folder to the new folder name with their content, type and script settings, reject unsafe paths, collisions with existing files or folders ignoring case, moving a folder inside itself and paths that would make a file exceed 255 characters, and record a version such as “Renamed folder scripts to tools”. References to old file or folder paths inside other files are not rewritten automatically. Save or discard unsaved edits before renaming; the **Rename** context-menu option is unavailable for root `SKILL.md`, read-only viewers and while a file has unsaved edits, and is locked in Prod. Read-only viewers can open, scroll and preview every file but never see **Save changes**, **Add file**, file or folder rename, **Delete**, script settings or version revert actions.

### Adding files and folders

**Add file** offers two ways to add text files:

- **New file** — enter a relative forward-slash path such as `references/guide.md`; folders are created automatically.
- **Upload files** — drag and drop files or whole folders, or choose files or a folder. Folder paths are preserved relative to the skill. The upload queue, per-file status and progress summary stay visible while files are added.

Supported file types are Markdown (`.md`, `.markdown`), Python (`.py`), JavaScript/TypeScript (`.js`, `.ts`), JSON, YAML, Shell (`.sh`), PowerShell (`.ps1`), CSV and plain text (`.txt`). Unsafe paths (absolute paths, `.` or `..` segments, backslashes, Windows-forbidden characters or reserved names, or paths over 255 characters), unsupported or empty files, duplicates ignoring case, files over 1 MB, skills over 100 files or 5 MB total show an inline error and create nothing.

### Updating `SKILL.md` and skill metadata

Saving the root `SKILL.md` (matched ignoring case) reads its YAML front matter. A valid `name` and `description` update the skill name and description immediately in the details header, browser title and skills list card. Missing fields keep their current values. An invalid or already-used name rejects the save with a clear error and changes neither the file nor the skill.

Renaming a custom or tenant-library skill through `SKILL.md` also updates stored agent references to the old name so they keep using the same skill. Global library skill names are fixed because every tenant shares them; a different front-matter name in a global library `SKILL.md` is rejected with a clear message. Nested `SKILL.md` files and other Markdown files never update skill metadata.

The skill details page has no **Edit skill** action; change the description and name through the root `SKILL.md` front matter. The **Edit** action on a skills list card still opens the edit dialog, which keeps its description, disabled and access fields. Its name field stays read-only; rename through the root `SKILL.md` instead.

### Version history and reverting

Every successful skill creation, GitHub import, file add, edit, rename or delete, folder rename, Python script-setting change, or name/description change records a version marked **Current** with its author, date and one-line summary such as “Created skill”, “Imported from GitHub”, “Edited SKILL.md”, “Added scripts/run.py”, “Renamed scripts/old.py to scripts/new.py”, “Renamed folder scripts to tools”, “Deleted references/old.md” or “Renamed skill”. Saving without changes does not create a duplicate version. The latest 50 versions per skill are kept; older non-current versions are pruned.

Versions are listed newest first. Selecting a version loads its snapshot and shows the skill name, description and files read-only in the Contents layout; a banner marks it as not the current version. Managers can choose **Revert to this version**, or **Make this the current version** for a version newer than the current one, after confirming. Reverting moves the **Current** marker and makes the live skill and files match the snapshot without creating or deleting versions, so you can move back to another version later. Read-only viewers and Prod mode cannot revert. A snapshot whose name is invalid or already used, or that would rename a global library skill, is rejected and nothing changes.

### Deleting files and scripts

Deleting the selected file confirms first, removes it from the tree and selects a neighboring file or shows the empty state; deleting a folder's last file removes the folder. **Script settings** stay available from a Python file's actions for users allowed to mark scripts runnable (super admins, tenant admins and orchestration managers, respecting library role gates) and are blocked in Prod. **Download** still downloads the skill's files as a zip.
