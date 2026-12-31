from pathlib import Path
from types import SimpleNamespace

import pytest

from segreport.report import render, render_compare


@pytest.mark.parametrize('root', ['/private/home', 'X:' + chr(92) + 'private', '//files/private'])
@pytest.mark.parametrize('renderer, mode, predictions', [
    (render, 'report', '--pred ./path/to/pred'),
    (render_compare, 'compare', '--pred-a ./path/to/pred_a --pred-b ./path/to/pred_b'),
])
def test_reproduce_command_masks_absolute_inputs(renderer, mode, predictions, root):
    config = SimpleNamespace(
        gt_dir=Path(f'{root}/ground truth'), pred_dir=Path(f'{root}/prediction'),
        pred_a_dir=Path(f'{root}/baseline'), pred_b_dir=Path(f'{root}/candidate'),
        out_dir=Path(f'{root}/results'), images_dir=Path('shared images'),
        pdf_font=Path(f'{root}/custom.otf'), labels=[1, 2], ignore_labels=[],
        spacing=None, top_k=5, bootstrap=1000, seed=0, lang='en', export_formats=('pdf',),
    )
    command = renderer._reproduce_command(SimpleNamespace(config=config))
    assert command == (
        f'segreport {mode} --gt ./path/to/gt {predictions} --out ./path/to/out '
        '--images "shared images" --labels 1,2 --export pdf --pdf-font ./path/to/font.ttf'
    )
