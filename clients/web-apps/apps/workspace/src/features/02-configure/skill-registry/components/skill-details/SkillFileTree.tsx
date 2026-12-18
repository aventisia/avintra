import { Input } from "@avplatform/ui";
import { useActionLock } from "@avplatform/ui/action-lock";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuTrigger,
  SimpleCMItem,
} from "@avplatform/ui/context-menu";
import { FolderGlyph } from "@avplatform/ui/folder-glyph";
import { cn } from "@avplatform/ui/lib";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import {
  type ItemInstance,
  hotkeysCoreFeature,
  selectionFeature,
  syncDataLoaderFeature,
} from "@headless-tree/core";
import { useTree } from "@headless-tree/react";
import {
  CaretRightIcon,
  FileCodeIcon,
  FileTextIcon,
  PencilSimpleIcon,
} from "@phosphor-icons/react";
import { useEffect, useMemo, useRef, useState } from "react";

import { SkillFileDto } from "../../dtos/skill-file.dto";
import { isMarkdownSkillFile } from "../../utils/skill-file-language.util";
import {
  isRootSkillMarkdown,
  validateSkillFilePath,
  validateSkillFolderPath,
} from "../../utils/skill-file-path.util";
import {
  type SkillFileTreeNode,
  buildSkillFileTree,
  getFileNodeId,
} from "../../utils/skill-file-tree.util";

type RootTreeItem = {
  id: "root";
  kind: "root";
  name: string;
  path: string;
};

type SkillTreeItem = SkillFileTreeNode | RootTreeItem;

const ROOT_ID = "root";

type SkillFileTreeProps = {
  files: Array<Pick<SkillFileDto, "fileName">>;
  selectedPath: string | null;
  dirtyPath?: string | null;
  canManageFiles?: boolean;
  onSelectFile: (fileName: string) => void;
  onRenameFile?: (oldFileName: string, newFileName: string) => Promise<void>;
  onRenameFolder?: (oldFolderPath: string, newFolderPath: string) => Promise<void>;
};

/**
 * Folder/file explorer for a skill's flat stored paths.
 */
export const SkillFileTree = ({
  files,
  selectedPath,
  dirtyPath,
  canManageFiles = false,
  onSelectFile,
  onRenameFile,
  onRenameFolder,
}: SkillFileTreeProps) => {
  const { locked } = useActionLock();
  const treeData = useMemo(() => buildSkillFileTree(files), [files]);
  const treeDataRef = useRef(treeData);
  const seenFolders = useRef(new Set<string>());
  const [renamingItemId, setRenamingItemId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  const [isRenameSubmitting, setIsRenameSubmitting] = useState(false);
  const submittingRenameRef = useRef(false);
  const pendingMenuRenameRef = useRef<{ itemId: string; data: SkillTreeItem } | null>(null);
  const renameInputRef = useRef<HTMLInputElement>(null);

  const tree = useTree<SkillTreeItem>({
    features: [syncDataLoaderFeature, selectionFeature, hotkeysCoreFeature],
    rootItemId: ROOT_ID,
    initialState: {
      expandedItems: treeData.expandedFolderIds,
      selectedItems: selectedPath ? [getFileNodeId(selectedPath)] : [],
    },
    getItemName: (item) => {
      const data = item.getItemData();
      return data.kind === "root" ? "Files" : data.name;
    },
    isItemFolder: (item) => {
      const data = item.getItemData();
      return data.kind === "folder" || data.kind === "root";
    },
    dataLoader: {
      getItem: (itemId) => {
        if (itemId === ROOT_ID) {
          return { id: "root", kind: "root", name: "", path: "" };
        }
        return treeDataRef.current.nodes[itemId];
      },
      getChildren: (itemId) =>
        itemId === ROOT_ID
          ? treeDataRef.current.rootChildren
          : (treeDataRef.current.childrenByParent[itemId] ?? []),
    },
    onPrimaryAction: (item) => {
      const data = item.getItemData();
      if (data.kind === "file") onSelectFile(data.fileName);
    },
  });

  useEffect(() => {
    // IMPORTANT NOTE: headless-tree swaps config during render but rebuilds its item list in an
    // effect, so dataLoader must read the last rebuilt treeData until this effect swaps and rebuilds.
    treeDataRef.current = treeData;
    tree.rebuildTree();
    const currentFolderIds = new Set(treeData.expandedFolderIds);
    for (const folderId of Array.from(seenFolders.current)) {
      if (!currentFolderIds.has(folderId)) seenFolders.current.delete(folderId);
    }
    const newFolderIds = treeData.expandedFolderIds.filter((id) => !seenFolders.current.has(id));
    for (const folderId of newFolderIds) {
      seenFolders.current.add(folderId);
      const folderItem = tree.getItemInstance(folderId);
      if (!folderItem.isExpanded()) folderItem.expand();
    }
  }, [tree, treeData]);

  useEffect(() => {
    tree.setSelectedItems(selectedPath ? [getFileNodeId(selectedPath)] : []);
  }, [selectedPath, tree]);

  const cancelRename = () => {
    if (submittingRenameRef.current) return;
    setRenamingItemId(null);
    setRenameError(null);
  };

  const canRenameItem = (data: SkillTreeItem) => {
    if (!canManageFiles || locked || dirtyPath) return false;
    if (data.kind === "root") return false;
    if (data.kind === "file" && isRootSkillMarkdown(data.fileName)) return false;
    return data.kind === "file" ? Boolean(onRenameFile) : Boolean(onRenameFolder);
  };

  const startRename = (itemId: string, data: SkillTreeItem) => {
    if (data.kind === "root") return;
    setRenamingItemId(itemId);
    setRenameValue(data.name);
    setRenameError(null);
  };

  const failRename = (message: string) => {
    setRenameError(message);
    requestAnimationFrame(() => {
      const input = renameInputRef.current;
      if (input && !input.disabled) input.focus();
    });
  };

  const commitRename = async () => {
    if (!renamingItemId || submittingRenameRef.current) return;
    if (!canManageFiles || locked || dirtyPath) {
      setRenamingItemId(null);
      setRenameError(null);
      return;
    }
    const node = treeData.nodes[renamingItemId];
    if (!node) {
      setRenamingItemId(null);
      setRenameError(null);
      return;
    }

    const trimmedName = renameValue.trim();
    if (!trimmedName) {
      failRename(node.kind === "folder" ? "Folder name is required." : "File name is required.");
      return;
    }
    if (trimmedName.includes("/") || trimmedName.includes("\\")) {
      failRename("Enter only the name, without slashes.");
      return;
    }
    if (trimmedName === node.name) {
      setRenamingItemId(null);
      setRenameError(null);
      return;
    }

    const parentPath = node.path.split("/").slice(0, -1).join("/");
    const newPath = parentPath ? `${parentPath}/${trimmedName}` : trimmedName;
    const existingFileNames = files.map((file) => file.fileName);

    if (node.kind === "file") {
      const otherFileNames = existingFileNames.filter(
        (name) => name.toLowerCase() !== node.fileName.toLowerCase(),
      );
      const pathError = validateSkillFilePath(newPath, otherFileNames);
      if (pathError) {
        failRename(pathError);
        return;
      }
      if (isRootSkillMarkdown(newPath)) {
        failRename("Another file cannot be renamed to root SKILL.md");
        return;
      }
    } else {
      const pathError = validateSkillFolderPath(newPath, existingFileNames, node.path);
      if (pathError) {
        failRename(pathError);
        return;
      }
    }

    setRenameError(null);
    submittingRenameRef.current = true;
    setIsRenameSubmitting(true);
    try {
      if (node.kind === "file") await onRenameFile?.(node.fileName, newPath);
      else await onRenameFolder?.(node.path, newPath);
      setRenamingItemId(null);
    } catch (failure) {
      failRename(getMutationErrorMessage(failure));
    } finally {
      submittingRenameRef.current = false;
      setIsRenameSubmitting(false);
    }
  };

  const renderItem = (item: ItemInstance<SkillTreeItem>) => {
    const data = item.getItemData() as SkillTreeItem | undefined;
    if (!data) return null;
    const meta = item.getItemMeta();
    const isFolder = data.kind === "folder";
    const isFile = data.kind === "file";
    const isSelected =
      isFile && selectedPath !== null && data.fileName.toLowerCase() === selectedPath.toLowerCase();
    const isDirty =
      isFile &&
      dirtyPath !== null &&
      dirtyPath !== undefined &&
      data.fileName.toLowerCase() === dirtyPath.toLowerCase();
    const isMarkdown = isFile && isMarkdownSkillFile(data.fileName);
    const isRenaming = renamingItemId === item.getId();

    const renameForm =
      data.kind === "root" ? null : (
        <form
          className="flex min-w-0 flex-1 items-center"
          onSubmit={(event) => {
            event.preventDefault();
            void commitRename();
          }}
          onClick={(event) => event.stopPropagation()}
          onContextMenu={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
        >
          <div className="min-w-0 flex-1">
            <Input
              ref={renameInputRef}
              autoFocus
              fieldSize="sm"
              value={renameValue}
              onChange={(event) => {
                setRenameValue(event.target.value);
                setRenameError(null);
              }}
              onFocus={(event) => event.currentTarget.select()}
              onBlur={() => {
                void commitRename();
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.preventDefault();
                  cancelRename();
                }
              }}
              aria-label={data.kind === "folder" ? "Folder name" : "File name"}
              aria-invalid={Boolean(renameError)}
              maxLength={255}
              disabled={isRenameSubmitting}
              className="h-7 min-w-0 font-mono text-xs"
            />
            {renameError && (
              <p role="alert" className="mt-0.5 text-[11px] font-medium text-bad">
                {renameError}
              </p>
            )}
          </div>
        </form>
      );

    const row = (
      <div
        key={item.getId()}
        {...item.getProps()}
        className={cn(
          "group flex min-h-8 select-none items-center gap-1.5 rounded-md pr-2 text-[13px] text-ink-2 outline-none transition-colors hover:bg-hover focus-visible:shadow-focus",
          isRenaming ? "cursor-default" : "cursor-pointer",
          isSelected && "bg-selected text-ink",
        )}
        style={{ paddingLeft: `${meta.level * 14 + 8}px` }}
      >
        {isFolder ? (
          <>
            <CaretRightIcon
              className={cn(
                "size-3 shrink-0 text-muted-foreground transition-transform",
                item.isExpanded() && "rotate-90",
              )}
            />
            <FolderGlyph className="size-4 shrink-0 text-primary-text" />
            {isRenaming ? (
              renameForm
            ) : (
              <>
                <span className="min-w-0 flex-1 truncate font-medium">{data.name}</span>
                <span className="shrink-0 rounded-sm bg-sunken px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                  {data.fileCount}
                </span>
              </>
            )}
          </>
        ) : (
          <>
            <span className="size-3 shrink-0" />
            {isMarkdown ? (
              <FileTextIcon className="size-4 shrink-0 text-muted-foreground" />
            ) : (
              <FileCodeIcon className="size-4 shrink-0 text-muted-foreground" />
            )}
            {isRenaming ? (
              renameForm
            ) : (
              <>
                <span className="min-w-0 flex-1 truncate">{data.name}</span>
                {isDirty && (
                  <span
                    aria-label="Unsaved changes"
                    title="Unsaved changes"
                    className="size-1.5 shrink-0 rounded-full bg-warn"
                  />
                )}
              </>
            )}
          </>
        )}
      </div>
    );
    if (!canRenameItem(data)) return row;

    return (
      <ContextMenu
        key={item.getId()}
        modal={false}
        onOpenChange={(open) => {
          if (open) pendingMenuRenameRef.current = null;
        }}
      >
        <ContextMenuTrigger asChild>{row}</ContextMenuTrigger>
        <ContextMenuContent
          onCloseAutoFocus={(event) => {
            const pending = pendingMenuRenameRef.current;
            if (!pending || pending.itemId !== item.getId()) return;
            pendingMenuRenameRef.current = null;
            event.preventDefault();
            // IMPORTANT NOTE: Radix focuses its closing menu content on item pointerleave, which
            // would blur a newly auto-focused inline input; mount the input only after the menu closes.
            startRename(pending.itemId, pending.data);
          }}
        >
          <SimpleCMItem
            content="Rename"
            Icon={PencilSimpleIcon}
            size="sm"
            disabled={isRenaming || isRenameSubmitting}
            onSelect={() => {
              pendingMenuRenameRef.current = { itemId: item.getId(), data };
            }}
          />
        </ContextMenuContent>
      </ContextMenu>
    );
  };

  return (
    <div
      {...tree.getContainerProps("Skill files")}
      className="flex h-full min-h-0 flex-col gap-0.5 overflow-auto p-2"
    >
      {tree.getItems().map(renderItem)}
    </div>
  );
};
