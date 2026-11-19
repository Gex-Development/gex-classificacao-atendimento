# Agendamento local (MVP): ciclo de hora em hora no Mac

Roda `motor ciclo` todo dia, toda hora, no minuto 05. O Mac precisa estar ligado e acordado.

```bash
# ligar
mkdir -p ~/Library/Logs/gex-motor
cp deploy/local/com.gex.motor-atendimento.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.gex.motor-atendimento.plist

# ver o que aconteceu
tail -f ~/Library/Logs/gex-motor/ciclo.log

# desligar
launchctl unload ~/Library/LaunchAgents/com.gex.motor-atendimento.plist
```

A saúde de cada execução fica em `ctl_ciclo` (uma linha por hora) e as falhas em `ctl_falha`.
Depois, o time de tech troca isso pelo agendamento da VPS rodando a imagem Docker.
