#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const result = { exit: 3, coverage: [], symbols: [], unresolved: [] };
try {
  const request = JSON.parse(fs.readFileSync(0, 'utf8'));
  const require = createRequire(path.join(request.tool_root, 'package.json'));
  const lock = ['package-lock.json', 'pnpm-lock.yaml', 'yarn.lock']
    .find((filename) => fs.existsSync(path.join(request.root, filename)));
  if (!lock) throw new Error('Project TypeScript lockfile is missing from the snapshot');
  const ts = require('typescript');
  if ([ts.version, `typescript@${ts.version}`].every((value) => value !== request.tool_version)) {
    throw new Error(`Locked TypeScript version mismatch: ${ts.version}`);
  }
  const lockData = fs.readFileSync(path.join(request.root, lock), 'utf8');
  if (lock === 'package-lock.json') {
    const npm = JSON.parse(lockData);
    const lockedVersion = npm.packages?.['node_modules/typescript']?.version ?? npm.dependencies?.typescript?.version;
    if (lockedVersion !== ts.version) throw new Error('Installed TypeScript differs from package-lock.json');
  } else {
    const escaped = ts.version.replaceAll('.', '\\.');
    const hasVersion = lock === 'pnpm-lock.yaml'
      ? new RegExp(`(?:^|\\n)\\s+['"]?typescript@${escaped}['"]?:`, 'm').test(lockData)
      : new RegExp(`(?:^|\\n)typescript@[^\\n]+:\\n\\s+version ["']?${escaped}(?:["']|\\s)`).test(lockData);
    if (!hasVersion) throw new Error(`Installed TypeScript ${ts.version} is absent from ${lock}`);
  }
  const liveLock = path.join(request.tool_root, lock);
  if (fs.existsSync(liveLock) && fs.readFileSync(liveLock, 'utf8') !== lockData) {
    throw new Error('Installed dependencies cannot be attributed to this snapshot lockfile');
  }
  const nodeModules = path.join(request.tool_root, 'node_modules');
  if (fs.existsSync(nodeModules) && request.root !== request.tool_root) {
    fs.symlinkSync(nodeModules, path.join(request.root, 'node_modules'), 'dir');
  }
  const roots = request.inputs.map((input) => path.resolve(request.root, input));
  const config = ts.findConfigFile(request.root, ts.sys.fileExists);
  if (!config) throw new Error('tsconfig.json is required');
  const loaded = ts.readConfigFile(config, ts.sys.readFile);
  if (loaded.error) throw new Error(ts.flattenDiagnosticMessageText(loaded.error.messageText, '\n'));
  const parsed = ts.parseJsonConfigFileContent(loaded.config, ts.sys, path.dirname(config));
  if (parsed.errors.length) throw new Error(ts.flattenDiagnosticMessageText(parsed.errors[0].messageText, '\n'));
  const options = { ...parsed.options, declaration: true, emitDeclarationOnly: true, noEmit: false,
    declarationMap: false, sourceMap: false, incremental: false, composite: false };
  const host = ts.createCompilerHost(options);
  const program = ts.createProgram(roots, options, host);
  const checker = program.getTypeChecker();
  const errors = ts.getPreEmitDiagnostics(program);
  if (errors.length) throw new Error(ts.flattenDiagnosticMessageText(errors[0].messageText, '\n'));
  for (const [index, root] of roots.entries()) {
    const file = program.getSourceFile(root);
    if (!file || !checker.getSymbolAtLocation(file)) throw new Error(`Unrecognized export entry: ${request.inputs[index]}`);
    // Declaration emit verifies compatibility with the project's actual compiler;
    // public signatures are normalized using the same program's type checker.
    const emitted = program.emit(file, () => {}, undefined, true);
    if (emitted.emitSkipped) throw new Error(`Declaration emit failed: ${request.inputs[index]}`);
    const detectDynamic = (node) => {
      if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
          /^(?:module\s*\.\s*exports|exports)(?:\b|\[)/.test(node.left.getText(file))) {
        throw new Error(`Unsupported CommonJS export: ${request.inputs[index]}`);
      }
      if (ts.isCallExpression(node) && /^(?:eval|Object\.assign|Object\.defineProperty)$/.test(node.expression.getText(file)) &&
          node.arguments.some((arg) => /^(?:exports|module\.exports)$/.test(arg.getText(file)))) {
        throw new Error(`Dynamic JS export: ${request.inputs[index]}`);
      }
      ts.forEachChild(node, detectDynamic);
    };
    detectDynamic(file);
    for (const exposed of checker.getExportsOfModule(checker.getSymbolAtLocation(file))) {
      const target = exposed.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(exposed) : exposed;
      const declaration = target.valueDeclaration ?? target.declarations?.[0];
      if (!declaration) throw new Error(`Unresolved export: ${exposed.name}`);
      const type = target.flags & (ts.SymbolFlags.Interface | ts.SymbolFlags.TypeAlias)
        ? checker.getDeclaredTypeOfSymbol(target) : checker.getTypeOfSymbolAtLocation(target, declaration);
      const kind = ts.SymbolFlags[target.flags] ?? String(target.flags);
      const flags = ts.TypeFormatFlags.NoTruncation | ts.TypeFormatFlags.InTypeAlias;
      const properties = (target.flags & (ts.SymbolFlags.Interface | ts.SymbolFlags.Class | ts.SymbolFlags.TypeAlias))
        ? checker.getPropertiesOfType(checker.getDeclaredTypeOfSymbol(target)).filter((member) => {
          const modifiers = member.declarations?.[0] && ts.getCombinedModifierFlags(member.declarations[0]);
          return !(modifiers & (ts.ModifierFlags.Private | ts.ModifierFlags.Protected));
        }).map((member) => {
          const memberType = checker.getTypeOfSymbolAtLocation(member, member.valueDeclaration ?? declaration);
          return `${member.name}${member.flags & ts.SymbolFlags.Optional ? '?' : ''}: ${checker.typeToString(memberType, declaration, flags)}`;
        }).sort() : [];
      const callable = [...checker.getSignaturesOfType(type, ts.SignatureKind.Call),
        ...checker.getSignaturesOfType(type, ts.SignatureKind.Construct)];
      const signature = callable.length ? callable.map((part) => checker.signatureToString(part, declaration, flags)).join(' | ')
        : checker.typeToString(type, declaration, flags);
      const prefix = roots.length > 1 ? `${request.inputs[index]}:` : '';
      const normalized = (properties.length ? `${signature} { ${properties.join('; ')} }` : signature)
        .replaceAll(request.root + path.sep, '');
      result.symbols.push({ kind, public_name: prefix + exposed.name, signature: normalized });
    }
    result.coverage.push(request.inputs[index]);
  }
  if (!result.coverage.length) throw new Error('No public entry files');
  result.exit = 0;
} catch (error) {
  result.unresolved.push(error.message);
}
process.stdout.write(JSON.stringify(result) + '\n');
process.exitCode = result.exit;
