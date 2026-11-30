package dev.wolklaw.gdtablet;

/** The two scripts run in the venue's page to put the generic account back in. GestionDirecte is not ours to
 *  change, so this works on any normal login form: find the visible password field, the text field before it,
 *  fill both the way a keyboard would (so React/Vue-style pages see the change) and submit the form. */
public final class LoginScript {
    private LoginScript() {}

    private static final String FIND =
        "var pw=null,all=document.querySelectorAll('input[type=password]');"
        + "for(var i=0;i<all.length;i++){var r=all[i].getBoundingClientRect();"
        + "if(r.width>0&&r.height>0){pw=all[i];break;}}";

    /** Returns true when a visible password field is on the page (a login form). */
    public static String detect() {
        return "(function(){" + FIND + "return !!pw;})()";
    }

    /** Fills the form with the generic account and submits it. Returns 'filled' or 'none'. */
    public static String fill(String user, String password) {
        return "(function(u,p){" + FIND + "if(!pw)return 'none';"
            + "var form=pw.form,inputs=(form||document).querySelectorAll('input'),user=null;"
            + "for(var j=0;j<inputs.length;j++){if(inputs[j]===pw)break;"
            + "var t=(inputs[j].getAttribute('type')||'text').toLowerCase();"
            + "if((t==='text'||t==='email'||t==='tel')&&inputs[j].offsetWidth>0)user=inputs[j];}"
            + "function set(el,v){Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,v);"
            + "el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}));}"
            + "if(user)set(user,u);set(pw,p);"
            + "var btn=(form||document).querySelector('button[type=submit],input[type=submit]');"
            + "if(form&&form.requestSubmit){if(btn)form.requestSubmit(btn);else form.requestSubmit();}"
            + "else if(btn)btn.click();else if(form)form.submit();"
            + "return 'filled';})(" + Json.quote(user) + "," + Json.quote(password) + ")";
    }
}
