import argparse
import os

import SimpleITK as sitk


def read_dicom_series(dicom_dir):
    reader = sitk.ImageSeriesReader()
    series_ids = reader.GetGDCMSeriesIDs(dicom_dir)

    if not series_ids:
        raise RuntimeError(f"没有在该文件夹中找到 DICOM series: {dicom_dir}")

    if len(series_ids) > 1:
        print(f"警告：该文件夹中发现 {len(series_ids)} 个 series，默认读取第 1 个。")
        for index, series_id in enumerate(series_ids):
            print(f"[{index}] {series_id}")

    file_names = reader.GetGDCMSeriesFileNames(dicom_dir, series_ids[0])
    reader.SetFileNames(file_names)
    return reader.Execute()


def print_image_info(name, image):
    print("\n" + "=" * 80)
    print(name)
    print("Size:     ", image.GetSize())
    print("Spacing:  ", image.GetSpacing())
    print("Origin:   ", image.GetOrigin())
    print("Direction:", image.GetDirection())
    print("PixelType:", image.GetPixelIDTypeAsString())


def rigid_registration(fixed, moving, sampling_percentage):
    fixed_f = sitk.Cast(fixed, sitk.sitkFloat32)
    moving_f = sitk.Cast(moving, sitk.sitkFloat32)

    initial_transform = sitk.CenteredTransformInitializer(
        fixed_f,
        moving_f,
        sitk.Euler3DTransform(),
        sitk.CenteredTransformInitializerFilter.GEOMETRY,
    )

    registration_method = sitk.ImageRegistrationMethod()

    registration_method.SetMetricAsMattesMutualInformation(
        numberOfHistogramBins=50,
    )
    registration_method.SetMetricSamplingStrategy(registration_method.RANDOM)
    registration_method.SetMetricSamplingPercentage(sampling_percentage)
    registration_method.SetInterpolator(sitk.sitkLinear)

    registration_method.SetOptimizerAsGradientDescent(
        learningRate=1.0,
        numberOfIterations=100,
        convergenceMinimumValue=1e-6,
        convergenceWindowSize=10,
    )
    registration_method.SetOptimizerScalesFromPhysicalShift()

    registration_method.SetShrinkFactorsPerLevel(shrinkFactors=[4, 2, 1])
    registration_method.SetSmoothingSigmasPerLevel(smoothingSigmas=[2, 1, 0])
    registration_method.SmoothingSigmasAreSpecifiedInPhysicalUnitsOn()
    registration_method.SetInitialTransform(initial_transform, inPlace=False)

    final_transform = registration_method.Execute(fixed_f, moving_f)

    print("\n刚性配准完成")
    print("Metric value:", registration_method.GetMetricValue())
    print("Stop condition:")
    print(registration_method.GetOptimizerStopConditionDescription())

    return final_transform


def resample_moving_to_fixed(fixed, moving, transform, default_pixel_value):
    moving_f = sitk.Cast(moving, sitk.sitkFloat32)

    return sitk.Resample(
        moving_f,
        fixed,
        transform,
        sitk.sitkLinear,
        default_pixel_value,
        moving_f.GetPixelID(),
    )


def get_common_body_bbox(fixed, moving_registered, threshold=-500, margin=10):
    fixed_f = sitk.Cast(fixed, sitk.sitkFloat32)
    moving_f = sitk.Cast(moving_registered, sitk.sitkFloat32)

    fixed_mask = fixed_f > threshold
    moving_mask = moving_f > threshold
    common_mask = fixed_mask & moving_mask

    connected_components = sitk.ConnectedComponent(common_mask)
    relabel = sitk.RelabelComponent(connected_components, sortByObjectSize=True)
    largest = relabel == 1

    stats = sitk.LabelShapeStatisticsImageFilter()
    stats.Execute(largest)

    if not stats.HasLabel(1):
        raise RuntimeError("没有找到共同有效区域，请检查两个期相是否同部位，或调低 threshold。")

    x, y, z, size_x, size_y, size_z = stats.GetBoundingBox(1)
    image_size = fixed.GetSize()

    start = [
        max(0, x - margin),
        max(0, y - margin),
        max(0, z - margin),
    ]
    end = [
        min(image_size[0], x + size_x + margin),
        min(image_size[1], y + size_y + margin),
        min(image_size[2], z + size_z + margin),
    ]
    crop_size = [
        end[0] - start[0],
        end[1] - start[1],
        end[2] - start[2],
    ]

    return start, crop_size


def crop_image(image, start, crop_size):
    return sitk.RegionOfInterest(image, size=crop_size, index=start)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Rigidly register two DICOM CT series and export nnU-Net style channels.",
    )
    parser.add_argument("--fixed-dir", required=True, help="基准 DICOM 序列文件夹")
    parser.add_argument("--moving-dir", required=True, help="待配准 DICOM 序列文件夹")
    parser.add_argument("--output-dir", required=True, help="输出文件夹")
    parser.add_argument("--case-id", default="case_001", help="nnU-Net case 名称")
    parser.add_argument(
        "--default-pixel-value",
        type=float,
        default=-1024.0,
        help="重采样时图像外部区域的默认填充值",
    )
    parser.add_argument(
        "--body-threshold",
        type=float,
        default=-500.0,
        help="用于估计身体有效区域的 CT 阈值",
    )
    parser.add_argument(
        "--crop-margin",
        type=int,
        default=10,
        help="共同有效区域裁剪时额外保留的体素边缘",
    )
    parser.add_argument(
        "--sampling-percentage",
        type=float,
        default=0.01,
        help="互信息配准的随机采样比例",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    os.makedirs(args.output_dir, exist_ok=True)

    print("\n读取 fixed DICOM series...")
    fixed = read_dicom_series(args.fixed_dir)

    print("\n读取 moving DICOM series...")
    moving = read_dicom_series(args.moving_dir)

    fixed = sitk.Cast(fixed, sitk.sitkFloat32)
    moving = sitk.Cast(moving, sitk.sitkFloat32)

    print_image_info("Fixed 原始图像", fixed)
    print_image_info("Moving 原始图像", moving)

    transform = rigid_registration(
        fixed,
        moving,
        sampling_percentage=args.sampling_percentage,
    )

    moving_registered = resample_moving_to_fixed(
        fixed,
        moving,
        transform,
        default_pixel_value=args.default_pixel_value,
    )
    print_image_info("Moving 配准并重采样后", moving_registered)

    fixed_uncropped_path = os.path.join(args.output_dir, "fixed_uncropped.nii.gz")
    moving_registered_uncropped_path = os.path.join(
        args.output_dir,
        "moving_registered_uncropped.nii.gz",
    )
    sitk.WriteImage(fixed, fixed_uncropped_path)
    sitk.WriteImage(moving_registered, moving_registered_uncropped_path)

    print("\n未裁剪结果已保存：")
    print(fixed_uncropped_path)
    print(moving_registered_uncropped_path)

    print("\n计算共同有效区域 bbox...")
    start, crop_size = get_common_body_bbox(
        fixed,
        moving_registered,
        threshold=args.body_threshold,
        margin=args.crop_margin,
    )

    print("Crop start:", start)
    print("Crop size: ", crop_size)

    fixed_cropped = crop_image(fixed, start, crop_size)
    moving_cropped = crop_image(moving_registered, start, crop_size)

    print_image_info("Fixed 裁剪后", fixed_cropped)
    print_image_info("Moving 裁剪后", moving_cropped)

    images_tr_dir = os.path.join(args.output_dir, "imagesTr")
    os.makedirs(images_tr_dir, exist_ok=True)

    fixed_output = os.path.join(images_tr_dir, f"{args.case_id}_0000.nii.gz")
    moving_output = os.path.join(images_tr_dir, f"{args.case_id}_0001.nii.gz")

    sitk.WriteImage(fixed_cropped, fixed_output)
    sitk.WriteImage(moving_cropped, moving_output)

    print("\n最终 nnU-Net 输入已保存：")
    print(fixed_output)
    print(moving_output)

    print("\n最终检查：")
    print("Fixed size:      ", fixed_cropped.GetSize())
    print("Moving size:     ", moving_cropped.GetSize())
    print("Fixed spacing:   ", fixed_cropped.GetSpacing())
    print("Moving spacing:  ", moving_cropped.GetSpacing())
    print("Fixed origin:    ", fixed_cropped.GetOrigin())
    print("Moving origin:   ", moving_cropped.GetOrigin())
    print("Fixed direction: ", fixed_cropped.GetDirection())
    print("Moving direction:", moving_cropped.GetDirection())

    if (
        fixed_cropped.GetSize() == moving_cropped.GetSize()
        and fixed_cropped.GetSpacing() == moving_cropped.GetSpacing()
        and fixed_cropped.GetOrigin() == moving_cropped.GetOrigin()
        and fixed_cropped.GetDirection() == moving_cropped.GetDirection()
    ):
        print("\n空间信息一致，可以作为 nnU-Net 多通道输入。")
    else:
        print("\n空间信息不一致，请检查流程。")

    print("\n下一步：用 ITK-SNAP 或 3D Slicer 打开两个文件做 overlay 检查。")


if __name__ == "__main__":
    main()
