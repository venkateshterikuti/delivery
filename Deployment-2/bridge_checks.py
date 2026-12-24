"""Optional native smoke tests. Use only in a network-isolated build environment.
The bridges talk to a temporary echo script. No gateway or deployment policy is loaded.
"""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ECHO = r'''
import base64,json,sys
assert sys.argv[1:]==['stream']
for count,line in enumerate(sys.stdin.buffer,1):
    value=json.loads(base64.b64decode(line.strip(),validate=True))
    if value=={'stop':True}: sys.exit(2)
    assert value=={'test':'café'}
    print(count,flush=True)
'''
JAVA = r'''
import java.io.IOException;
import java.nio.file.Path;
class Probe {
    public static void main(String[] args) throws Exception {
        try (var bridge=new LpaBridge(Path.of(args[0]),Path.of(args[1]),15000)) {
            String msg="{\n\"test\":\"café\"}";
            for(int i=1;i<=2;i++) if(!bridge.dispatch(msg).equals(Integer.toString(i))) throw new AssertionError();
            for (String bad:new String[]{"{\"stop\":true}",msg}) {
                try {bridge.dispatch(bad); throw new AssertionError();}
                catch(IOException expected) {}
            }
        }
    }
}
'''
CS = r'''
using System;
using System.IO;
using System.Threading;
await using var bridge=new LpaBridge(args[0],args[1],TimeSpan.FromSeconds(15));
string msg="{\n\"test\":\"café\"}";
for(int i=1;i<=2;i++)
    if(await bridge.DispatchAsync(msg,CancellationToken.None)!=i.ToString()) throw new Exception();
try {await bridge.DispatchAsync("{\"stop\":true}",CancellationToken.None); throw new Exception();}
catch(IOException) {}
try {await bridge.DispatchAsync(msg,CancellationToken.None); throw new Exception();}
catch(ObjectDisposedException) {}
'''

def check(language, folder):
    def write(name, text):
        (folder/name).write_text(text, encoding='utf-8')
    env={k:v for k,v in os.environ.items() if not k.upper().startswith('LPA_')}
    env.update(DOTNET_CLI_HOME=str(folder),DOTNET_NOLOGO='1',DOTNET_CLI_TELEMETRY_OPTOUT='1',
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true',NUGET_PACKAGES=str(folder/'packages'))
    def run(*cmd):
        subprocess.run(cmd,cwd=folder,env=env,check=True,timeout=90,stdin=subprocess.DEVNULL)
    write('echo.py',ECHO)
    inputs=(sys.executable,str(folder/'echo.py'))
    if language=='java':
        shutil.copyfile(HERE/'LpaBridge.java.in',folder/'LpaBridge.java')
        write('Probe.java',JAVA)
        run('javac','-proc:none','-encoding','UTF-8','--release','21','LpaBridge.java','Probe.java')
        run('java','-cp','.', 'Probe',*inputs)
    else:
        shutil.copyfile(HERE/'LpaBridge.cs.in',folder/'LpaBridge.cs')
        write('Program.cs',CS)
        write('NuGet.Config','<configuration><packageSources><clear/></packageSources></configuration>')
        write('Probe.csproj','''<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
        <TargetFramework>net8.0</TargetFramework><OutputType>Exe</OutputType>
        <Nullable>enable</Nullable><NuGetAudit>false</NuGetAudit></PropertyGroup></Project>''')
        run('dotnet','restore','--configfile','NuGet.Config')
        run('dotnet','build','--no-restore','--disable-build-servers')
        run('dotnet','bin/Debug/net8.0/Probe.dll',*inputs)
    print(language,'bridge reuse, UTF-8 framing and refusal after worker failure passed')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('language',choices=['java','dotnet'])
    with tempfile.TemporaryDirectory() as tmp:
        check(parser.parse_args().language,Path(tmp))
