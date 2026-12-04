# Run from the extracted vaaniops_cloud_demo directory. Requires gcloud and python.
$ErrorActionPreference = 'Stop'
$project = $env:VAANIOPS_DEPLOY_PROJECT
if (-not $project) { throw "Set VAANIOPS_DEPLOY_PROJECT to your own Google Cloud project ID." }
$region = 'asia-south1'
$service = 'vaaniops-judge-demo'
$saName = 'vaaniops-judge-demo'
$sa = "$saName@$project.iam.gserviceaccount.com"
# Use the Windows CLI wrapper and check the actual process exit code.
$gcloudCmd = (Get-Command gcloud.cmd -ErrorAction Stop).Source
function G {
    # Windows PowerShell can treat native stderr as a PowerShell error.
    # Do not terminate on informational stderr; terminate on nonzero exit.
    $ErrorActionPreference = 'Continue'
    & $gcloudCmd @args
    $exitCode = $LASTEXITCODE
    if ($exitCode -ne 0) { throw "gcloud command failed (exit $exitCode). Review the preceding error before retrying." }
}
Set-Location $PSScriptRoot
G services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com aiplatform.googleapis.com iam.googleapis.com --project=$project
$accounts = @(G iam service-accounts list --project=$project --format='value(email)')
if ($accounts -notcontains $sa) {
    G iam service-accounts create $saName --display-name='VaaniOps judge demo' --project=$project
} else {
    Write-Host 'Using existing demo service account.'
}
G projects add-iam-policy-binding $project --member="serviceAccount:$sa" --role='roles/aiplatform.user' --condition=None --quiet | Out-Null
$existingSecrets = @(G secrets list --project=$project --format='value(name)' | ForEach-Object { ($_ -split '/')[-1] })
foreach ($name in @('vaaniops-judge-password','vaaniops-judge-supervisor-password')) {
    if ($existingSecrets -notcontains $name) {
        $temp = [System.IO.Path]::GetTempFileName()
        try {
            $password = & python -c "import secrets; print(secrets.token_urlsafe(32))"
            if ($LASTEXITCODE -ne 0) { throw 'Password generation failed' }
            [System.IO.File]::WriteAllText($temp, $password, [System.Text.UTF8Encoding]::new($false))
            G secrets create $name --replication-policy=automatic --data-file=$temp --project=$project
        } finally { Remove-Item $temp -Force -ErrorAction SilentlyContinue; Remove-Variable password -ErrorAction SilentlyContinue }
    }
    G secrets add-iam-policy-binding $name --member="serviceAccount:$sa" --role='roles/secretmanager.secretAccessor' --project=$project --quiet | Out-Null
}
# IAM allows reviewers to reach the app's password gate; the app protects every HTTP/WS route.
G run deploy $service --source=. --project=$project --region=$region --service-account=$sa --allow-unauthenticated --port=8080 --memory=1Gi --cpu=1 --min-instances=0 --max-instances=1 --concurrency=10 --timeout=240 --set-env-vars="GOOGLE_CLOUD_PROJECT=$project,GOOGLE_CLOUD_LOCATION=asia-south1,GOOGLE_GENAI_USE_ENTERPRISE=TRUE" --set-secrets='VAANIOPS_DEMO_PASSWORD=vaaniops-judge-password:latest,VAANIOPS_SUPERVISOR_PASSWORD=vaaniops-judge-supervisor-password:latest' --quiet
G run services describe $service --project=$project --region=$region --format='value(status.url)'

