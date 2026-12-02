#!/usr/bin/env python3
"""百度贴吧自动签到 - GitHub Actions 入口

用法:
    python run.py                          # 自动读取环境变量 BDUSS
    python run.py --bduss "your_bduss"     # 命令行传入 BDUSS
"""

import argparse
import logging
import os
import random
import time

from tieba_client import TiebaClient

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(asctime)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def parse_args() -> str:
    parser = argparse.ArgumentParser(description="百度贴吧自动签到")
    parser.add_argument(
        "--bduss",
        default=None,
        help="贴吧 BDUSS Cookie 值（优先级高于环境变量）",
    )
    args = parser.parse_args()

    bduss = args.bduss or os.environ.get("BDUSS", "")
    if not bduss:
        parser.error("请通过 --bduss 参数或 BDUSS 环境变量提供 BDUSS")
    return bduss


def main() -> None:
    bduss = parse_args()
    client = TiebaClient(bduss)

    logger.info("正在获取 tbs...")
    tbs = client.get_tbs()
    if not tbs:
        logger.error("获取 tbs 失败，退出")
        raise SystemExit(1)

    logger.info("正在获取关注的贴吧列表...")
    try:
        forums = client.get_favorites()
    except RuntimeError as exc:
        logger.error("无法确认完整的贴吧列表: %s", exc)
        raise SystemExit(1) from exc
    if not forums:
        logger.error("未获取到关注的贴吧，不能确认今日签到完成")
        raise SystemExit(1)

    total = len(forums)
    logger.info("开始签到 %d 个贴吧", total)

    # 最多三轮：仅重试本次运行中失败的贴吧，成功或已签到的不再请求。
    pending = list(enumerate(forums, 1))
    final_status: dict[int, str] = {}
    max_rounds = 3
    for attempt in range(1, max_rounds + 1):
        if attempt > 1:
            wait = 30 * (attempt - 1)
            logger.info("%d 个贴吧尚未签到，%d 秒后开始第 %d 轮",
                        len(pending), wait, attempt)
            time.sleep(wait)

        retry = []
        for pos, (idx, forum) in enumerate(pending, 1):
            time.sleep(random.uniform(1.0, 2.5))
            if pos % 10 == 0:
                extra = random.uniform(5, 10)
                logger.info("本轮处理 %d/%d 个贴吧，休息 %.1fs",
                            pos, len(pending), extra)
                time.sleep(extra)

            fid = forum.get("id", "")
            fname = forum.get("name", "")
            result = client.sign_forum(fid, fname, tbs)
            status = result["status"]
            final_status[idx] = status
            prefix = f"【{fname}】({idx}/{total})"

            if status == "success":
                rank_str = f" 第 {result['rank']} 个签到" if result["rank"] else ""
                logger.info("%s 签到成功%s", prefix, rank_str)
            elif status == "exist":
                logger.info("%s %s", prefix, result["message"])
            elif status == "shield":
                logger.warning("%s %s", prefix, result["message"])
            else:
                logger.error("%s 签到失败: %s", prefix, result["message"])
                retry.append((idx, forum))

        if not retry:
            break
        pending = retry

    stats = {status: sum(value == status for value in final_status.values())
             for status in ("success", "exist", "shield", "error")}
    logger.info(
        "\n========== 签到汇总 ==========\n"
        "贴吧总数: %d\n"
        "签到成功: %d\n"
        "已经签到: %d\n"
        "被屏蔽的: %d\n"
        "签到失败: %d\n"
        "================================",
        total, stats["success"], stats["exist"], stats["shield"], stats["error"],
    )

    # 只有每个贴吧都返回成功或今日已签到，才允许保存每日完成标记。
    if stats["success"] + stats["exist"] != total:
        logger.error("今日签到尚未全部完成，等待后续定时任务补签")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
