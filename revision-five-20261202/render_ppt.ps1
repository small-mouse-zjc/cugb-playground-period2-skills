$ErrorActionPreference='Stop'
$testDirectory=(Resolve-Path (Join-Path $PSScriptRoot '../../five-rebuild-checks')).Path
$powerpoint=New-Object -ComObject PowerPoint.Application
try {
  foreach($name in @('wide','classic','portrait','idx','sample')) {
    $sourcePath=Join-Path $testDirectory ('switched-'+$name+'.pptx')
    $deck=$powerpoint.Presentations.Open($sourcePath, $true, $false, $false)
    try {
      Write-Output ('Opened '+$name+': '+$deck.Slides.Count+' slides')
      if($deck.Slides.Count -ne 3){throw 'PowerPoint did not load all slides'}
      $deck.SaveAs((Join-Path $testDirectory ('switched-'+$name+'.pdf')),32)
      $imageDirectory=Join-Path $testDirectory ('render-'+$name)
      New-Item -ItemType Directory -Force $imageDirectory | Out-Null
      $ratio=$deck.PageSetup.SlideHeight / $deck.PageSetup.SlideWidth
      for($i=1;$i -le $deck.Slides.Count;$i++) {
        $deck.Slides.Item($i).Export((Join-Path $imageDirectory ('slide-'+$i+'.png')),'PNG',1440,[int](1440*$ratio))
      }
      Write-Output ('Rendered '+$name+': '+$deck.Slides.Count+' slides')
    } finally {$deck.Close()}
  }
} finally {$powerpoint.Quit()}
