# 本地配方文件 · FilmShelf 1.7

JSON 支持单个对象、数组或带 `version: 1` 和 `rows` 的对象。CSV 支持 UTF-8，可带 BOM，首行为英文列名，每个参数单独一列。可用 Excel 另存为 CSV UTF-8。应用不直接读取 XLSX。必填项为 `name` 和 `filmSimulation`，JSON 参数可嵌套在 `settings`。机型参照应用筛选列表，未填时只在全部机型下浏览。为避免误写，导入时不连接相机，不自动分配档位。

```json
{"name":"Morning Light","zh":"晨光","author":"Me","models":["X-T3","X-T2"],"settings":{"filmSimulation":"Provia","dynamicRange":"DR100","whiteBalance":"Daylight","wbRed":"+1","wbBlue":"-1"}}
```

```csv
name,zh,author,models,filmSimulation,dynamicRange,whiteBalance,wbRed,wbBlue
Morning Light,晨光,Me,X-T3|X-T2,Provia,DR100,Daylight,+1,-1
```

可选元数据包括 `date`、`source`、`zhText`、`enText`、`notes` 和 `notesZH`。备注在 JSON 中为字符串数组，在 CSV 中为带引号的多行文本。完整参数列见[格式定义](../recipeio/exchange.py)，也可导出「原创示例」取得模板。CSV 为有公式风险的文本添加单引号。模型和字段拼写错误时取消整批导入。导入内容以文件为准，请先核对相机是否支持该胶片模拟和档位参数。

仅交换文字和参数。单个文件最大 4 MiB，库总数上限 1000，含 8 套示例。导入按规范化内容去重，同名不同内容分别保存。图片、收藏状态、档位备份和输出目录不会导出。导入库单独保存，升级不删除旧版缓存，也不会自动载入或转存旧版缓存。请仅使用有权处理的文件。

Use UTF-8 JSON or CSV. Export examples for a template. Only `name` and `filmSimulation` are required. Separate CSV models with `|`. Imported camera lists are declarations, not compatibility guarantees. File access is local, additive and independent of USB operations.
