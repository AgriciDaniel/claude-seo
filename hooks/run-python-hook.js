#!/usr/bin/env node
"use strict";

const { spawnSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const tty = require("tty");

// Same list as valid_extensions in validate-schema.py. The hook fires on every
// Edit and Write, so skip the Python probe for files that cannot hold JSON-LD.
const SCHEMA_FILE_EXTENSIONS = [".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".php", ".ejs", ".jsonld"];

// The skip belongs to the schema hook only; any other hook script always runs.
const SCHEMA_HOOK_SCRIPT = "validate-schema.py";

// Zero-Python-spawn fast-path for file-tool credential checks.
const PRETOOL_GUARD_SCRIPT = "pretool-guard.py";
const FILE_TOOLS = new Set(["Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Grep", "Glob"]);
const SEARCH_TOOLS = new Set(["Grep", "Glob"]);
const MAX_STDIN_BYTES = 16 * 1024 * 1024;
const PROBE_SENTINEL = "CLAUDE_SEO_PY_OK";
// As in scripts/runtime.py: no code from PYTHONPATH or the user site folder. Python then also ignores
// PYTHONUTF8, so UTF-8 mode is an option here.
const ISOLATED = ["-I", "-X", "utf8"];
// Oldest Python that can parse the hook scripts (from __future__ import annotations).
const MIN_PYTHON = [3, 7];
// Filesystems that are case-insensitive by default; mirrors _norm_compare in pretool-guard.py.
const CASE_INSENSITIVE_PLATFORMS = new Set(["win32", "darwin"]);

function isSchemaHook(hookScript) {
  return path.basename(hookScript) === SCHEMA_HOOK_SCRIPT;
}

function isPretoolGuardHook(hookScript) {
  return path.basename(hookScript) === PRETOOL_GUARD_SCRIPT;
}

function cannotHoldSchema(filePath) {
  // An unsubstituted "${tool_input.file_path}" leaves the path to the stdin event.
  if (!filePath || filePath.includes("${")) {
    return false;
  }
  const lower = filePath.toLowerCase();
  return !SCHEMA_FILE_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function getHomeDir() {
  if (process.platform === "win32") {
    return process.env.USERPROFILE || process.env.HOME || os.homedir();
  }
  return process.env.HOME || process.env.USERPROFILE || os.homedir();
}

function expandTilde(rawPath, homeDir) {
  if (rawPath === "~") {
    return homeDir;
  }
  if (rawPath.startsWith("~/") || rawPath.startsWith("~\\")) {
    return path.join(homeDir, rawPath.slice(2));
  }
  return rawPath;
}

function resolveRealPath(targetPath, depth = 0) {
  const absPath = path.resolve(targetPath);
  if (depth > 40) {
    return absPath;
  }
  const trailing = [];
  let cur = absPath;
  while (true) {
    try {
      const real = fs.realpathSync(cur);
      return trailing.length ? path.join(real, ...trailing.reverse()) : real;
    } catch (_err) {
      try {
        const stat = fs.lstatSync(cur);
        if (stat.isSymbolicLink()) {
          const linkTarget = fs.readlinkSync(cur);
          const resolvedTarget = path.resolve(path.dirname(cur), linkTarget);
          const combined = trailing.length
            ? path.join(resolvedTarget, ...trailing.reverse())
            : resolvedTarget;
          return resolveRealPath(combined, depth + 1);
        }
      } catch (_lstatErr) {
        // Path segment does not exist yet; continue walking up to an existing ancestor.
      }
      const parent = path.dirname(cur);
      if (parent === cur) {
        return absPath;
      }
      trailing.push(path.basename(cur));
      cur = parent;
    }
  }
}

function normCompare(pathStr) {
  const normalized = path.normalize(pathStr);
  return CASE_INSENSITIVE_PLATFORMS.has(process.platform) ? normalized.toLowerCase() : normalized;
}

function isWithin(candidate, directory) {
  const cand = normCompare(candidate);
  let base = normCompare(directory);
  if (cand === base) {
    return true;
  }
  if (!base.endsWith(path.sep)) {
    base += path.sep;
  }
  return cand.startsWith(base);
}

function uniqueList(items) {
  return Array.from(new Set(items));
}

function stripNtfsAdsAndTrailing(p) {
  const dir = path.dirname(p);
  const base = path.basename(p);
  if (!base) {
    return p;
  }
  const cleaned = base.split(":")[0].replace(/[. ]+$/, "");
  return dir && dir !== "." ? path.join(dir, cleaned) : cleaned;
}

function protectedHomeTargets() {
  const homeDir = getHomeDir();
  const homeVariants = uniqueList([
    path.resolve(homeDir),
    resolveRealPath(homeDir),
  ]);
  const homeNorms = new Set(homeVariants.map(normCompare));
  const protectedDirs = [];
  for (const h of homeVariants) {
    const cfgDir = path.join(h, ".config", "claude-seo");
    for (const dvar of uniqueList([path.resolve(cfgDir), resolveRealPath(cfgDir)])) {
      const dnorm = normCompare(dvar);
      if (!homeNorms.has(dnorm) && path.dirname(dvar) !== dvar) {
        protectedDirs.push(dvar);
      }
    }
  }

  for (const envName of ["CLAUDE_SEO_PROFILE_DIR", "CLAUDE_SEO_CONFIG_DIR"]) {
    const rawDir = (process.env[envName] || "").trim();
    if (rawDir && !(rawDir.startsWith("~") && rawDir.length > 1 && rawDir[1] !== "/" && rawDir[1] !== "\\")) {
      const expandedDir = expandTilde(rawDir, homeDir);
      if (envName === "CLAUDE_SEO_CONFIG_DIR" || path.isAbsolute(expandedDir)) {
        const dirVariants = uniqueList([
          path.resolve(expandedDir),
          resolveRealPath(expandedDir),
        ]);
        for (const dvar of dirVariants) {
          const dnorm = normCompare(dvar);
          if (!homeNorms.has(dnorm) && path.dirname(dvar) !== dvar) {
            protectedDirs.push(dvar);
          }
        }
      }
    }
  }

  const protectedFiles = [];
  const rawShopifyEnv = (process.env.SHOPIFY_ENV || "").trim();
  if (rawShopifyEnv && !(rawShopifyEnv.startsWith("~") && rawShopifyEnv.length > 1 && rawShopifyEnv[1] !== "/" && rawShopifyEnv[1] !== "\\")) {
    const expandedShopify = expandTilde(rawShopifyEnv, homeDir);
    protectedFiles.push(path.resolve(expandedShopify), resolveRealPath(expandedShopify));
  }

  const sharedClaudeFiles = [];
  for (const h of homeVariants) {
    for (const target of [
      path.join(h, ".claude.json"),
      path.join(h, ".claude", "settings.json"),
      path.join(h, ".claude", "settings.local.json"),
    ]) {
      sharedClaudeFiles.push(path.resolve(target), resolveRealPath(target));
    }
  }

  return {
    protectedDirs: uniqueList(protectedDirs),
    protectedFiles: uniqueList(protectedFiles),
    sharedClaudeFiles: uniqueList(sharedClaudeFiles),
    homeDir,
  };
}

function searchTargetsProtectedStore(toolName, toolInput) {
  const keys = toolName === "Grep" ? ["glob"] : ["pattern", "glob"];
  for (const key of keys) {
    const val = toolInput[key];
    if (typeof val === "string" && /(shopify-env[*?. ]*(?:$|[\\/,}:])|\.config[\\/]+claude-seo)/i.test(val)) {
      return val;
    }
  }
  return null;
}

// Leading path segments of a glob that contain no wildcard, e.g. "a/b" for "a/b/*.json".
function globLiteralPrefix(pattern) {
  const literal = [];
  for (const part of pattern.split(/[\\/]+/)) {
    if (/[*?[\]{}]/.test(part)) {
      break;
    }
    literal.push(part);
  }
  return literal.join(path.sep);
}

// Where each search glob points once its literal prefix is joined to the search roots.
function searchPatternTargets(toolName, toolInput, bases) {
  const targets = [];
  const keys = toolName === "Grep" ? ["glob"] : ["pattern", "glob"];
  for (const key of keys) {
    const val = toolInput[key];
    const prefix = typeof val === "string" ? globLiteralPrefix(val.trim()) : "";
    if (!prefix) {
      continue;
    }
    if (path.isAbsolute(prefix) || prefix.startsWith("~")) {
      targets.push(prefix);
    } else {
      targets.push(...bases.map((base) => path.join(base, prefix)));
    }
  }
  return targets;
}

function checkCredentialStoreFast(toolName, toolInput) {
  if (!toolInput || typeof toolInput !== "object" || Array.isArray(toolInput)) {
    return {
      decision: "block",
      reason: `${toolName} payload is malformed (tool_input must be an object).`,
    };
  }

  if (SEARCH_TOOLS.has(toolName)) {
    const matchedPattern = searchTargetsProtectedStore(toolName, toolInput);
    if (matchedPattern) {
      return {
        decision: "block",
        reason:
          `Direct ${toolName} pattern '${matchedPattern}' targets isolated claude-seo or ` +
          ".shopify-env credential stores.",
      };
    }
  }

  const rawPaths = [];
  for (const key of ["file_path", "path", "notebook_path"]) {
    if (toolInput[key] !== undefined && toolInput[key] !== null) {
      if (typeof toolInput[key] !== "string") {
        return {
          decision: "block",
          reason: `${toolName} ${key} must be a string.`,
        };
      }
      const trimmed = toolInput[key].trim();
      if (trimmed) {
        rawPaths.push(trimmed);
      }
    }
  }
  if (rawPaths.length === 0) {
    if (SEARCH_TOOLS.has(toolName)) {
      rawPaths.push(process.cwd());
    } else {
      return { decision: "allow", reason: "" };
    }
  }
  // Grep returns the text of every file below its root; Glob returns names only.
  const grepRoots = toolName === "Grep" ? rawPaths.slice() : [];
  if (SEARCH_TOOLS.has(toolName)) {
    rawPaths.push(...searchPatternTargets(toolName, toolInput, rawPaths.slice()));
  }

  for (const trimmed of rawPaths) {
    // Delegate ~username/... paths to Python so os.path.expanduser stays the single source of truth.
    if (trimmed.startsWith("~") && trimmed.length > 1 && trimmed[1] !== "/" && trimmed[1] !== "\\") {
      return { decision: "delegate_python", reason: "" };
    }
  }

  const { protectedDirs, protectedFiles, sharedClaudeFiles, homeDir } = protectedHomeTargets();
  const protectedFileNorms = new Set(protectedFiles.map((p) => normCompare(stripNtfsAdsAndTrailing(p))));
  const sharedFileNorms = new Set(sharedClaudeFiles.map((p) => normCompare(stripNtfsAdsAndTrailing(p))));

  let askHit = null;
  for (const rawPath of rawPaths) {
    const expanded = expandTilde(rawPath, homeDir);
    const cleanedExpanded = stripNtfsAdsAndTrailing(expanded);
    const candidates = uniqueList([
      path.resolve(expanded),
      resolveRealPath(expanded),
      path.resolve(cleanedExpanded),
      resolveRealPath(cleanedExpanded),
    ]);

    for (const cand of candidates) {
      const base = path.basename(cand);
      const cleanedBase = base.split(":")[0].replace(/[. ]+$/, "").toLowerCase();
      if (cleanedBase === ".shopify-env") {
        return {
          decision: "block",
          reason:
            `Direct ${toolName} access to '${rawPath}' is blocked: .shopify-env files ` +
            "contain Shopify credentials and must only be accessed through bundled auth helpers.",
        };
      }
      const candNorm = normCompare(stripNtfsAdsAndTrailing(cand));
      if (protectedFileNorms.has(candNorm)) {
        return {
          decision: "block",
          reason:
            `Direct ${toolName} access to '${rawPath}' is blocked: $SHOPIFY_ENV contains ` +
            "Shopify credentials and must only be accessed through bundled auth helpers.",
        };
      }
      for (const pdir of protectedDirs) {
        if (isWithin(cand, pdir)) {
          return {
            decision: "block",
            reason:
              `Direct ${toolName} access to '${rawPath}' is blocked: files under ` +
              "~/.config/claude-seo/, $CLAUDE_SEO_PROFILE_DIR, or $CLAUDE_SEO_CONFIG_DIR are isolated " +
              "credential/config stores. Use the bundled auth status scripts instead of reading secrets into context.",
          };
        }
      }
    }

    if (!askHit) {
      for (const cand of candidates) {
        const candNorm = normCompare(stripNtfsAdsAndTrailing(cand));
        if (sharedFileNorms.has(candNorm)) {
          askHit = {
            decision: "ask",
            reason:
              `Direct ${toolName} access to '${rawPath}' targets shared Claude Code config ` +
              "(~/.claude.json, ~/.claude/settings.json, or ~/.claude/settings.local.json), " +
              "which may contain MCP or API secrets. Confirm before proceeding.",
          };
          break;
        }
      }
    }
  }

  for (const rawPath of grepRoots) {
    const expanded = expandTilde(rawPath, homeDir);
    const roots = uniqueList([path.resolve(expanded), resolveRealPath(expanded)]);
    const holds = (target) => fs.existsSync(target) && roots.some((root) => isWithin(target, root));
    const store = protectedDirs.find(holds);
    if (store) {
      return {
        decision: "block",
        reason:
          `Grep from '${rawPath}' is blocked: it would also read '${store}', an isolated ` +
          "claude-seo credential/config store. Search a narrower folder that does not contain it.",
      };
    }
    const shared = askHit ? undefined : sharedClaudeFiles.find(holds);
    if (shared) {
      askHit = {
        decision: "ask",
        reason:
          `Grep from '${rawPath}' would also read shared Claude Code config ('${shared}'), ` +
          "which may contain MCP or API secrets. Confirm, or search a narrower folder.",
      };
    }
  }

  return askHit || { decision: "allow", reason: "" };
}

function stripWrappingQuotes(value) {
  return value.replace(/^["']|["']$/g, "");
}

function pythonCandidates() {
  const candidates = [];
  if (process.env.CLAUDE_SEO_PYTHON) {
    candidates.push({
      label: "CLAUDE_SEO_PYTHON",
      exe: stripWrappingQuotes(process.env.CLAUDE_SEO_PYTHON),
      args: [],
    });
  }
  candidates.push(
    { label: "py -3", exe: "py", args: ["-3"] },
    { label: "python3", exe: "python3", args: [] },
    { label: "python", exe: "python", args: [] },
  );
  return candidates;
}

function isStoreStubOutput(text) {
  return /Microsoft Store|WindowsApps|App execution alias|was not found/i.test(text);
}

function probe(candidate) {
  // Must parse on Python 2 as well, so an old interpreter is skipped instead of crashing later.
  const script =
    `import sys; print('${PROBE_SENTINEL}' if sys.version_info >= (${MIN_PYTHON.join(", ")}) else 'TOO_OLD')`;
  const result = spawnSync(candidate.exe, [...candidate.args, "-I", "-c", script], {
    encoding: "utf8",
  });
  const stdout = (result.stdout || "").trim();
  const stderr = result.stderr || "";
  return result.status === 0 && stdout === PROBE_SENTINEL && !isStoreStubOutput(stderr);
}

function readAllStdin(callback, maxBytes = MAX_STDIN_BYTES) {
  let isTty = false;
  try {
    isTty = tty.isatty(0);
  } catch (_err) {
    isTty = false;
  }
  if (isTty) {
    callback("", false);
    return;
  }
  const chunks = [];
  let totalBytes = 0;
  let overflow = false;
  let finished = false;
  const done = (text) => {
    if (finished) {
      return;
    }
    finished = true;
    callback(text, overflow);
  };
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => {
    if (overflow) {
      return;
    }
    totalBytes += Buffer.byteLength(chunk, "utf8");
    if (totalBytes > maxBytes) {
      overflow = true;
      chunks.length = 0;
      process.stdin.destroy();
      done("");
      return;
    }
    chunks.push(chunk);
  });
  process.stdin.on("end", () => {
    done(chunks.join(""));
  });
  process.stdin.on("error", () => {
    done(chunks.join(""));
  });
  process.stdin.resume();
}

function runPythonHook(hookScript, hookArgs, spawnOpts, failClosed = false) {
  const errorExitCode = failClosed ? 2 : 1;
  for (const candidate of pythonCandidates()) {
    if (!probe(candidate)) {
      continue;
    }
    const result = spawnSync(candidate.exe, [...candidate.args, ...ISOLATED, hookScript, ...hookArgs], spawnOpts);
    if (result.error) {
      continue;
    }
    if (result.status === null) {
      process.exit(errorExitCode);
    }
    if (failClosed && result.status !== 0 && result.status !== 2) {
      // Claude Code blocks a tool call only on exit 2; any other failure of a gate must still block.
      console.error(
        `Blocked by claude-seo PreToolUse guard: ${path.basename(hookScript)} failed ` +
          `(exit ${result.status}), failing closed.`,
      );
      process.exit(2);
    }
    process.exit(result.status);
  }

  console.error(
    `Claude SEO hook could not find Python ${MIN_PYTHON.join(".")} or newer. ` +
      "Tried CLAUDE_SEO_PYTHON, py -3, python3, python.",
  );
  process.exit(errorExitCode);
}

function handlePretoolGuard(hookScript, hookArgs, stdinText, overflow) {
  if (overflow) {
    console.error(
      `Blocked by claude-seo PreToolUse guard: stdin payload exceeded ${MAX_STDIN_BYTES} bytes.`,
    );
    process.exit(2);
  }
  if (!stdinText || !stdinText.trim()) {
    // The gates for paid and read-only MCP tools pass this flag in hooks.json.
    if (hookArgs.includes("--fail-closed")) {
      console.error("Blocked by claude-seo PreToolUse guard: the PreToolUse event is empty.");
      process.exit(2);
    }
    process.exit(0);
  }

  let event = null;
  try {
    event = JSON.parse(stdinText);
  } catch (_err) {
    console.error(
      "Blocked by claude-seo PreToolUse guard: Malformed PreToolUse JSON payload.",
    );
    process.exit(2);
  }

  if (!event || typeof event !== "object" || Array.isArray(event)) {
    console.error(
      "Blocked by claude-seo PreToolUse guard: Malformed PreToolUse event: expected a JSON object.",
    );
    process.exit(2);
  }
  if (typeof event.tool_name !== "string" || !event.tool_name.trim()) {
    console.error(
      "Blocked by claude-seo PreToolUse guard: Malformed PreToolUse event: tool_name must be a non-empty string.",
    );
    process.exit(2);
  }

  if (
    event.hook_event_name !== "PostToolUse" &&
    FILE_TOOLS.has(event.tool_name)
  ) {
    const { decision, reason } = checkCredentialStoreFast(event.tool_name, event.tool_input);
    if (decision === "delegate_python") {
      runPythonHook(
        hookScript,
        hookArgs,
        { input: stdinText, stdio: ["pipe", "inherit", "inherit"] },
        true,
      );
      return;
    }
    if (decision === "block") {
      console.error(`Blocked by claude-seo PreToolUse guard: ${reason}`);
      process.exit(2);
    }
    if (decision === "ask") {
      const askPayload = {
        hookSpecificOutput: {
          hookEventName: "PreToolUse",
          permissionDecision: "ask",
          permissionDecisionReason: reason,
        },
      };
      process.stdout.write(`${JSON.stringify(askPayload)}\n`);
      process.exit(0);
    }
    process.exit(0);
  }

  runPythonHook(
    hookScript,
    hookArgs,
    {
      input: stdinText,
      stdio: ["pipe", "inherit", "inherit"],
    },
    true,
  );
}

function main() {
  const [, , hookScript, ...hookArgs] = process.argv;
  if (!hookScript || (isSchemaHook(hookScript) && cannotHoldSchema(hookArgs[0]))) {
    process.exit(0);
  }

  if (isPretoolGuardHook(hookScript)) {
    readAllStdin((stdinText, overflow) => {
      handlePretoolGuard(hookScript, hookArgs, stdinText, overflow);
    });
    return;
  }

  runPythonHook(hookScript, hookArgs, { stdio: "inherit" }, false);
}

main();
