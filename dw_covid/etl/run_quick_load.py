"""Runner rápido: converte CSV→Parquet se necessário e executa a carga para staging.

Uso:
    python etl/run_quick_load.py

Opções:
    --skip-convert  : não tenta converter CSV para Parquet (usa CSV diretamente)
"""
import argparse
import subprocess
from pathlib import Path
import sys


def run_cmd(cmd_list):
    print("# ", " ".join(cmd_list))
    res = subprocess.run(cmd_list, shell=False)
    if res.returncode != 0:
        raise SystemExit(res.returncode)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--skip-convert', action='store_true')
    args = p.parse_args()

    # scripts directory (dw_covid/etl)
    scripts_dir = Path(__file__).resolve().parent
    project_dir = scripts_dir.parent

    # localizar o Parquet ou CSV em possíveis locais
    repo_root = project_dir.parent
    parquet_candidates = [
        project_dir / 'data' / 'MICRODADOS.parquet',
        repo_root / 'data' / 'MICRODADOS.parquet',
        Path.cwd() / 'data' / 'MICRODADOS.parquet'
    ]
    csv_candidates = [
        project_dir / 'data' / 'MICRODADOS.csv',
        repo_root / 'data' / 'MICRODADOS.csv',
        Path.cwd() / 'data' / 'MICRODADOS.csv'
    ]

    parquet = next((p for p in parquet_candidates if p.exists()), None)
    csv = next((c for c in csv_candidates if c.exists()), None)

    convert_script = scripts_dir / 'convert_to_parquet.py'
    load_script = scripts_dir / 'load_staging.py'

    if parquet is None:
        if args.skip_convert:
            print('Arquivo Parquet não encontrado. Use --skip-convert somente se já existir o Parquet.')
            raise SystemExit(2)

        if csv is None:
            print('Nem Parquet nem CSV foram encontrados nos caminhos esperados:')
            for p in parquet_candidates + csv_candidates:
                print(' -', p)
            raise SystemExit(2)

        print('Parquet não encontrado. Convertendo CSV para Parquet...')
        run_cmd([sys.executable, str(convert_script), '--input', str(csv), '--output', str(csv.with_suffix('.parquet'))])
        parquet = csv.with_suffix('.parquet')
    else:
        print('Parquet encontrado, pulando conversão.')

    print('Executando carga de staging...')
    run_cmd([sys.executable, str(load_script)])


if __name__ == '__main__':
    main()
