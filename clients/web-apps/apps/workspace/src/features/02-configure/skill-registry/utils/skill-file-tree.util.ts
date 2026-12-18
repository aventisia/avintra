export type SkillFileTreeNode =
  | {
      id: string;
      kind: "folder";
      name: string;
      path: string;
      fileCount: number;
    }
  | {
      id: string;
      kind: "file";
      name: string;
      path: string;
      fileName: string;
    };

export type SkillFileTree = {
  nodes: Record<string, SkillFileTreeNode>;
  rootChildren: string[];
  childrenByParent: Record<string, string[]>;
  expandedFolderIds: string[];
};

const FOLDER_ID_PREFIX = "folder:";
const FILE_ID_PREFIX = "file:";

export const getFolderNodeId = (path: string): string => `${FOLDER_ID_PREFIX}${path.toLowerCase()}`;
export const getFileNodeId = (path: string): string => `${FILE_ID_PREFIX}${path.toLowerCase()}`;

const comparePaths = (a: string, b: string): number =>
  a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });

const isRootSkillFile = (path: string): boolean => path.toLowerCase() === "skill.md";

/**
 * Builds the derived folder tree for a flat list of skill file paths, with the
 * root SKILL.md pinned first and every folder carrying its descendant file count.
 */
export const buildSkillFileTree = (files: Array<{ fileName: string }>): SkillFileTree => {
  const nodes: Record<string, SkillFileTreeNode> = {};
  const childIds = new Map<string, Set<string>>();
  const rootChildren = new Set<string>();

  const addChild = (parentId: string | null, childId: string) => {
    if (parentId === null) {
      rootChildren.add(childId);
      return;
    }
    const children = childIds.get(parentId) ?? new Set<string>();
    children.add(childId);
    childIds.set(parentId, children);
  };

  const ensureFolder = (path: string): SkillFileTreeNode => {
    const id = getFolderNodeId(path);
    const existing = nodes[id];
    if (existing) return existing;
    const folder: SkillFileTreeNode = {
      id,
      kind: "folder",
      name: path.split("/").pop() ?? path,
      path,
      fileCount: 0,
    };
    nodes[id] = folder;
    return folder;
  };

  for (const file of files) {
    const segments = file.fileName.split("/");
    let parentFolderPath: string | null = null;
    for (let index = 0; index < segments.length - 1; index++) {
      const folderPath = segments.slice(0, index + 1).join("/");
      const folder = ensureFolder(folderPath);
      addChild(parentFolderPath ? getFolderNodeId(parentFolderPath) : null, folder.id);
      parentFolderPath = folderPath;
    }

    const fileNode: SkillFileTreeNode = {
      id: getFileNodeId(file.fileName),
      kind: "file",
      name: segments[segments.length - 1],
      path: file.fileName,
      fileName: file.fileName,
    };
    nodes[fileNode.id] = fileNode;
    addChild(parentFolderPath ? getFolderNodeId(parentFolderPath) : null, fileNode.id);
  }

  const sortNodeIds = (ids: string[], parentId: string | null): string[] =>
    [...ids].sort((a, b) => {
      const nodeA = nodes[a];
      const nodeB = nodes[b];
      if (parentId === null) {
        const rootPin = Number(isRootSkillFile(nodeB.path)) - Number(isRootSkillFile(nodeA.path));
        if (rootPin !== 0) return rootPin;
      }
      const folderRank = Number(nodeB.kind === "folder") - Number(nodeA.kind === "folder");
      return folderRank !== 0 ? folderRank : comparePaths(nodeA.path, nodeB.path);
    });

  const sortedChildrenByParent: Record<string, string[]> = {};
  const countFiles = (parentId: string | null): number => {
    const ids = sortNodeIds(
      parentId === null ? [...rootChildren] : [...(childIds.get(parentId) ?? [])],
      parentId,
    );
    if (parentId === null) {
      rootChildren.clear();
      ids.forEach((id) => rootChildren.add(id));
    } else {
      sortedChildrenByParent[parentId] = ids;
    }

    let total = 0;
    for (const id of ids) {
      const node = nodes[id];
      if (node.kind === "folder") {
        const descendants = countFiles(id);
        node.fileCount = descendants;
        total += descendants;
      } else {
        total += 1;
      }
    }
    return total;
  };

  countFiles(null);

  const expandedFolderIds = Object.values(nodes)
    .filter((node) => node.kind === "folder")
    .sort((a, b) => comparePaths(a.path, b.path))
    .map((node) => node.id);

  return {
    nodes,
    rootChildren: [...rootChildren],
    childrenByParent: sortedChildrenByParent,
    expandedFolderIds,
  };
};

/**
 * Flattens the tree into depth-first display order for fallback selection and neighbor lookup.
 */
export const getOrderedSkillFilePaths = (files: Array<{ fileName: string }>): string[] => {
  const tree = buildSkillFileTree(files);
  const ordered: string[] = [];

  const visit = (parentId: string | null) => {
    const ids = parentId === null ? tree.rootChildren : (tree.childrenByParent[parentId] ?? []);
    for (const id of ids) {
      const node = tree.nodes[id];
      if (node.kind === "folder") visit(id);
      else ordered.push(node.fileName);
    }
  };

  visit(null);
  return ordered;
};

/**
 * Selects the default file for a contents view: the root SKILL.md when present,
 * otherwise the first file in tree order.
 */
export const getDefaultSkillFilePath = (files: Array<{ fileName: string }>): string | null => {
  const rootSkill = files.find((file) => isRootSkillFile(file.fileName));
  if (rootSkill) return rootSkill.fileName;
  return getOrderedSkillFilePaths(files)[0] ?? null;
};

/**
 * Picks the file adjacent to a removed path in tree order, or null when no files remain.
 */
export const getNeighborSkillFilePath = (
  files: Array<{ fileName: string }>,
  removedPath: string,
): string | null => {
  const ordered = getOrderedSkillFilePaths(files);
  const removed = removedPath.toLowerCase();
  const index = ordered.findIndex((path) => path.toLowerCase() === removed);
  if (index < 0) return getDefaultSkillFilePath(files);
  return ordered[index + 1] ?? ordered[index - 1] ?? null;
};
