# 医学图像配准脚本

用于多期相 CT DICOM 序列的刚性配准、批量 QC、共同有效区域裁剪，并导出 nnU-Net 多通道输入格式。

## 功能

- 读取两个 DICOM 序列：基准序列和待配准序列
- 使用 Mattes 互信息做三维刚性配准
- 将待配准序列重采样到基准序列空间
- 计算两个期相的共同身体有效区域
- 保存为 nnU-Net `imagesTr` 双通道格式
- 批量读取同一病例下的 `seriesXXX` 序列
- 配准前根据 header 空间信息做初筛
- 配准后生成无标签 QC 指标和 overlay PNG
- 自动比较 identity resample 和 rigid registration，避免 rigid 把本来接近对齐的序列配歪

## 安装

建议使用虚拟环境：

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 使用

### 单个 moving 序列配准

```bash
python scripts/dicom_rigid_registration_nnunet.py \
  --fixed-dir /路径/基准序列 \
  --moving-dir /路径/待配准序列 \
  --output-dir /路径/输出目录 \
  --case-id case_001
```

### 同一病例批量配准和 QC

病例目录建议整理为：

```text
data/CASE001/
  series003/
  series005/
  series006/
```

运行：

```bash
python scripts/batch_registration_qc.py \
  --case-dir data/CASE001 \
  --output-dir registration_qc_output \
  --case-id CASE001
```

批量脚本会自动选择切片数最多的序列作为 fixed image，然后把其他 `seriesXXX` 作为 moving image 逐个处理。

输出结构示例：

```text
registration_qc_output/
  imagesTr/
    CASE001_0000.nii.gz
    CASE001_0001.nii.gz
  uncropped/
  qc_png/
    CASE001_series005_identity_qc_WARNING.png
  logs/
    CASE001_header_compare.csv
    CASE001_qc_results.csv
    CASE001_final_log.json
```

其中：

- `header_compare.csv`：配准前的 z 轴重叠比例、spacing 差异、direction 差异等；
- `qc_results.csv`：identity 和 rigid 的 Dice、共同区域比例、质心距离、MI、NCC 对比；
- `qc_png/`：fixed、moving、红绿叠加和差异图，方便快速观察配准效果；
- `imagesTr/`：最终保留下来的多通道 nnU-Net 输入。

输出结构示例：

```text
registration_output/
  fixed_uncropped.nii.gz
  moving_registered_uncropped.nii.gz
  imagesTr/
    case_001_0000.nii.gz
    case_001_0001.nii.gz
```

## 参数

- `--fixed-dir`：基准期相 / 基准序列的 DICOM 文件夹
- `--moving-dir`：待配准期相 / 待配准序列的 DICOM 文件夹
- `--output-dir`：输出文件夹
- `--case-id`：nnU-Net case 名称，默认 `case_001`
- `--default-pixel-value`：重采样外部填充值，CT 默认 `-1024`
- `--body-threshold`：身体区域阈值，CT 默认 `-500`
- `--crop-margin`：裁剪时额外保留的边缘，默认 `10`
- `--sampling-percentage`：互信息随机采样比例，默认 `0.01`
- `--case-dir`：批量脚本的病例文件夹，下面应包含 `seriesXXX`
- `--only-keep-qc-pass`：批量脚本只保留 QC PASS 的序列；默认保留 PASS 和 WARNING
- `--no-header-warning`：批量脚本不让 header WARNING 的序列进入后续配准

## 检查

脚本运行完成后，建议用 ITK-SNAP 或 3D Slicer 打开：

```text
fixed_uncropped.nii.gz
moving_registered_uncropped.nii.gz
imagesTr/case_001_0000.nii.gz
imagesTr/case_001_0001.nii.gz
```

用叠加显示检查配准结果是否合理。

## 说明

这是一个学习和实验脚本，适合用于同一病例内部不同期相 CT 的初步空间对齐。正式实验前仍需要人工检查配准质量。
