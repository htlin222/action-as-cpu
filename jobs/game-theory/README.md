# 賽局理論影片

6 支章導讀、61 支分節短片。每支影片有約三段原創講解、動態圖解、Edge TTS 臺灣國語旁白和繁體字幕。GitHub Release 提供 720p MP4、含 SRT 的各章 ZIP 和影片目錄。

腳本位於 `lessons/01.txt` 到 `lessons/06.txt`。以 `@00` 標記章導讀，其他節按原目錄順序編號。每個標題之後依序放三組圖解描述和旁白。

使用現有的 `compute` workflow 在 GitHub Actions 算圖。修改後可從包含這個 job 的 GitHub 分支手動觸發，填入 `job=game-theory`、`shards=20` 與新 `tag`。各 runner 按節次分配影片，發佈前檢查每支片的編碼、音畫時長與字幕完整性。
