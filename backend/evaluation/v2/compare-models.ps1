# One stage at a time, so that the Cloudflare dashboard can be checked in between.
#   probe     one question to the cheapest model, to see whether Cloudflare accepts requests
#   screen    8 development questions, by default for the two cheapest free models
#   complete  the other 16 development questions, for a model that passed the screening
#   validate  the 24 holdout questions, for the chosen model only
param(
    [Parameter(Mandatory)][ValidateSet('probe', 'screen', 'complete', 'validate')][string]$Stage,
    [string]$Configs = '@cf/google/gemma-4-26b-a4b-it=none,@cf/zai-org/glm-4.7-flash=none',
    [int]$Used = 0,
    [int]$Limit = 8500,
    [int]$Repeat = 1,
    [int]$Workers = 3,
    # Thinking counts towards this limit.
    [int]$MaxTokens = 1024
)
if ($Stage -in 'complete', 'validate' -and -not $PSBoundParameters.ContainsKey('Configs')) { throw 'Name the chosen model with -Configs' }
$options = @{ Label = $Stage; Configs = $Configs; Used = $Used; Limit = $Limit; Repeat = $Repeat; Workers = $Workers; MaxTokens = $MaxTokens }
switch ($Stage) {
    'probe' {
        $options.Only = 'd15'
        $options.Configs = '@cf/zai-org/glm-4.7-flash=none'
    }
    'screen' { $options.Only = 'd05,d06,d07,d11,d15,d18,d19,d22' }
    'complete' { $options.Only = 'd01,d02,d03,d04,d08,d09,d10,d12,d13,d14,d16,d17,d20,d21,d23,d24' }
    'validate' { $options.Cases = 'holdout' }
}
& (Join-Path $PSScriptRoot 'run.ps1') @options
