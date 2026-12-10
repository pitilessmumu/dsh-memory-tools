/** 工作区里 `.dsh-switchman` 这个目录名，只在这一个文件里出现（木木 2026-11-13 定）。
 *
 * 由来：宿主四份 js 里原来有二十三处 `join(cwd, ".dsh-switchman", ...)`，同一个路径值抄了
 * 二十三遍——要改目录名，得挨个摸一遍，漏一处就是线上某一间悄悄调不到。他的原话是「同一个
 * 路径值写七遍，一个 if 就能解决的问题，你为什么要撞七次墙」。所以收成一个常量加两个函数：
 * 以后添第八个入口、或者子目录挪一格，只动这里。
 *
 * 判据只有一条：这几份 js 里不许再出现字面量 ".dsh-switchman"（注释和给人看的提示语除外）。
 */

import { join } from "node:path";

/** 工作区里插件目录的名字。改它之前先想清楚：备份、账本、记忆全在这个树下。 */
export const SW_DIR = ".dsh-switchman";

/** 拼这个树下的路径：swPath(cwd, "state", "journal.jsonl")。 */
export function swPath(cwd, ...parts) {
	return join(cwd, SW_DIR, ...parts);
}

/** 主程序入口——外面只留这一个门（2026-11-12 定的）。六处起进程的门都走它。 */
export function mainEntry(cwd) {
	return swPath(cwd, "v3", "run", "main", "main.py");
}
