import argparse

def parse_args():
    parser = argparse.ArgumentParser(
        description="Process imaging data for the PDP study."
    )

    parser.add_argument(
        "--input-dir", type=str, required=True,
        help="Path to the input directory"
    )
    parser.add_argument(
        "--output-dir", type=str, required=True,
        help="Path where outputs should be saved"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview actions without making changes"
    )

    return parser.parse_args()

def main():
    args = parse_args()
    print(args)  # You can inspect the full namespace here

    # Access individual values like this:
    print(f"Input dir: {args.input_dir}")
    print(f"Output dir: {args.output_dir}")
    if args.dry_run:
        print("Running in dry-run mode.")

if __name__ == "__main__":
    main()
