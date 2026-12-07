param([string]$InputDeck=(Join-Path $PSScriptRoot 'prepared.pptx'), [string]$OutputRoot=(Join-Path $PSScriptRoot 'output'), [string]$SpecPath=(Join-Path $PSScriptRoot 'deck.json'))
$ErrorActionPreference='Stop'
$InputDeck=(Resolve-Path -LiteralPath $InputDeck).Path
$OutputRoot=[IO.Path]::GetFullPath($OutputRoot)
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
$renderRoot = Join-Path $OutputRoot 'render'
New-Item -ItemType Directory -Force -Path $renderRoot | Out-Null
$spec = Get-Content -LiteralPath $SpecPath -Raw -Encoding utf8 | ConvertFrom-Json
function RgbColor([string]$hex) {
    return [Convert]::ToInt32($hex.Substring(0,2),16) + 256*[Convert]::ToInt32($hex.Substring(2,2),16) + 65536*[Convert]::ToInt32($hex.Substring(4,2),16)
}
$app = New-Object -ComObject PowerPoint.Application
$before = $app.Presentations.Count
$deck = $null
try {
    $deck = $app.Presentations.Open2007($InputDeck,-1,0,0,-1)
    if ($deck.Slides.Count -ne $spec.slides.Count) { throw 'Incorrect slide count' }
    # Convert the renderer's comparison table into a fully editable native table.
    for ($index=0; $index -lt $spec.slides.Count; $index++) {
        $data=$spec.slides[$index]
        $slide=$deck.Slides.Item($index+1)
        if ($data.type -eq 'table') {
            $top=1.96*72; $bottom=6.1*72
            for ($n=$slide.Shapes.Count; $n -ge 1; $n--) {
                $shape=$slide.Shapes.Item($n)
                if ($shape.Top -ge ($top-0.1) -and $shape.Top -lt $bottom) { $shape.Delete() }
            }
            $rowHeight=[Math]::Min(1.05, (6.1-2.45-0.1)/$data.rows.Count)*72
            $tableShape=$slide.Shapes.AddTable($data.rows.Count+1,$data.columns.Count,36,$top,12.333*72,0.49*72+$rowHeight*$data.rows.Count)
            $tableShape.Name='Methods table'
            $table=$tableShape.Table
            $sum=($data.widths|Measure-Object -Sum).Sum
            for ($column=1; $column -le $data.columns.Count; $column++) {
                $table.Columns.Item($column).Width=12.333*72*$data.widths[$column-1]/$sum
            }
            for ($row=1; $row -le $data.rows.Count+1; $row++) {
                $table.Rows.Item($row).Height=$(if($row -eq 1){0.49*72}else{$rowHeight})
                for ($column=1; $column -le $data.columns.Count; $column++) {
                    $cell=$table.Cell($row,$column)
                    $shape=$cell.Shape
                    $text=$(if($row -eq 1){$data.columns[$column-1]}else{$data.rows[$row-2][$column-1]})
                    $shape.TextFrame.TextRange.Text=$text
                    $shape.TextFrame.MarginLeft=8; $shape.TextFrame.MarginRight=8
                    $shape.TextFrame.MarginTop=4; $shape.TextFrame.MarginBottom=4
                    $shape.TextFrame.VerticalAnchor=3
                    $font=$shape.TextFrame.TextRange.Font
                    $font.Name='Arial'; $font.Size=[single]$(if($row -eq 1){17.5}elseif($column -eq 1){18}else{16})
                    $font.Bold=$(if($row -eq 1 -or $column -eq 1){-1}else{0})
                    $font.Color.RGB=RgbColor '202621'
                    $shape.Fill.ForeColor.RGB=$(if($row -eq 1){RgbColor 'F0F3EF'}else{RgbColor 'FFFFFF'})
                    for ($border=1; $border -le 6; $border++) { $cell.Borders.Item($border).Visible=0 }
                    if ($row -lt $data.rows.Count+1) {
                        $cell.Borders.Item(3).Visible=-1; $cell.Borders.Item(3).Weight=0.5
                        $cell.Borders.Item(3).ForeColor.RGB=RgbColor 'CDD7CD'
                    }
                }
            }
        }
        for ($n=1; $n -le $slide.Shapes.Count; $n++) {
            $shape=$slide.Shapes.Item($n)
            if ($shape.HasChart -eq -1) {
                $shape.Chart.ChartArea.Font.Name='Arial'
                $shape.Chart.SeriesCollection(1).DataLabels().Font.Name='Arial'
            }
            if ($shape.HasTextFrame -eq -1 -and $shape.TextFrame.HasText -eq -1) {
                $text=$shape.TextFrame.TextRange.Text
                if ($text -eq 'github.com/uselesspart/hackernews_project') {
                    $shape.ActionSettings.Item(1).Hyperlink.Address='https://github.com/uselesspart/hackernews_project'
                }
                if ($data.type -eq 'cover' -and $text -eq $data.date) { $shape.TextFrame.TextRange.Font.Italic=-1 }
            }
        }
    }
    $final=Join-Path $OutputRoot 'HN-Tech-Analytics.pptx'
    $deck.SaveAs($final,24)
    $deck.SaveAs((Join-Path $OutputRoot 'HN-Tech-Analytics.pdf'),32)
    $geometry=@()
    for ($n=1; $n -le $deck.Slides.Count; $n++) {
        $slide=$deck.Slides.Item($n)
        $slide.Export((Join-Path $renderRoot ('slide-{0:00}.png' -f $n)),'PNG',1600,900)
        foreach ($shape in $slide.Shapes) {
            if ($shape.HasTextFrame -eq -1 -and $shape.TextFrame.HasText -eq -1) {
                $range=$shape.TextFrame.TextRange
                $geometry+=@{slide=$n; name=$shape.Name; text=$range.Text; top=$shape.Top; left=$shape.Left; width=$shape.Width; height=$shape.Height; textHeight=$range.BoundHeight; textWidth=$range.BoundWidth}
            }
        }
    }
    $geometry|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $OutputRoot 'powerpoint-geometry.json') -Encoding utf8
    Write-Output "PowerPoint rendered $($deck.Slides.Count) slides; native table and chart included"
    Write-Output $final
} finally {
    if ($null -ne $deck) { $deck.Close(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($deck) }
    if ($before -eq 0 -and $app.Presentations.Count -eq 0) { $app.Quit() }
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
